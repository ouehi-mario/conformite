"""Calculs gardés en mémoire (comme st.cache_data) et source des données des pages de livraison.

Les résultats sont repérés par l'empreinte des fichiers : un même fichier n'est lu qu'une fois, quelle que soit
la page. Les règles sont celles de traca/application (les mêmes que la version Streamlit)."""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from io import BytesIO

import pandas as pd
from openpyxl import load_workbook

from traca.application import conformite as cas_conf
from traca.application import sources
from traca.application import suivi as cas_suivi
from traca.application import suivi_traca as cas_traca
from traca.domaine import suivi_traca as stt

from .espace import MODE_OCEANTRACE, Espace

_CACHE: OrderedDict = OrderedDict()
_VERROU = threading.Lock()
TAILLE_CACHE = 48


def memo(*cle, calcul):
    """Résultat de calcul() gardé sous la clé ; les plus anciens sont oubliés au-delà de TAILLE_CACHE."""
    with _VERROU:
        if cle in _CACHE:
            _CACHE.move_to_end(cle)
            return _CACHE[cle]
    valeur = calcul()
    with _VERROU:
        _CACHE[cle] = valeur
        while len(_CACHE) > TAILLE_CACHE:
            _CACHE.popitem(last=False)
    return valeur


def vider() -> None:
    with _VERROU:
        _CACHE.clear()


def nb_lignes(esp: Espace, role: str) -> int:
    """Lignes de données de la plus grande feuille du classeur."""
    def calcul():
        wb = load_workbook(BytesIO(esp.octets(role)), read_only=True)
        try:
            return max(((ws.max_row or 0) - 1 for ws in wb.worksheets), default=0)
        finally:
            wb.close()
    return memo("nb_lignes", esp.empreinte(role), calcul=calcul)


def feuilles(esp: Espace, role: str) -> list[str]:
    return memo("feuilles", esp.empreinte(role), calcul=lambda: sources.feuilles(esp.octets(role)))


def feuille_registre(esp: Espace) -> str:
    noms = feuilles(esp, "ocean")
    choisie = esp.feuille_registre()
    return choisie if choisie in noms else sources.feuille_registre_par_defaut(noms)


# ------------------------------------------------------------------ conformité
def conformite(esp: Espace, verifications: tuple[str, ...]) -> tuple[cas_conf.Resultat, list[str]]:
    """Contrôle du registre OCEAN par rapport aux référentiels chargés ; renvoie (résultat, référentiels)."""
    charges = [s for s, r in (("RA", "ra"), ("FT", "ft")) if esp.a(r)]
    verifs = tuple(n for n in verifications if cas_conf.PAR_NOM[n].referentiel in charges)
    utiles = [s for s in charges if any(cas_conf.PAR_NOM[n].referentiel == s for n in verifs)]
    roles = {"OCEAN": "ocean", "RA": "ra", "FT": "ft"}
    besoins = ["OCEAN"] + utiles
    cle = tuple((s, esp.empreinte(roles[s])) for s in besoins)

    def calcul():
        return cas_conf.controler({s: esp.octets(roles[s]) for s in besoins},
                                  {s: esp.nom(roles[s]) for s in besoins}, list(verifs))
    return memo("conformite", cle, verifs, calcul=calcul), utiles


# ------------------------------------------------------------------ source des pages de livraison
class Manque(Exception):
    """Fichiers à charger avant d'ouvrir la page."""

    def __init__(self, manques: list[str]):
        super().__init__(", ".join(manques))
        self.manques = manques


@dataclass
class Source:
    reg: pd.DataFrame
    liv: pd.DataFrame
    nom: str
    cle: tuple                       # repère des fichiers utilisés (pour les calculs gardés en mémoire)
    registre_nom: str = ""
    livraisons_nom: str = ""
    classeur: str | None = None      # rôle du classeur OceanTrace (feuille SUIVI TRACA), sinon None
    sans_code: list = field(default_factory=list)
    ignores: list = field(default_factory=list)


def source(esp: Espace, registre_requis: bool = True, livraisons_requises: bool = True) -> Source:
    """Registre + livraisons (fichiers sources ou classeur OceanTrace), livraisons rattachées au planteur de
    leur code plantation dans « Per farm », puis codes écrits autrement rapprochés (comme la version Streamlit)."""
    if esp.mode == MODE_OCEANTRACE:
        if not esp.a("oceantrace"):
            raise Manque(["le classeur OceanTrace"])
        e = esp.empreinte("oceantrace")
        nom = esp.nom("oceantrace")
        reg, liv = memo("oceantrace", e, calcul=lambda: sources.charger_oceantrace(esp.octets("oceantrace")))
        cle, plantations = ("ot", e), {}
        reg_nom, liv_nom, classeur = f"{nom} [Registre]", f"{nom} [Livraison]", "oceantrace"
    else:
        e_reg, e_liv = esp.empreinte("ocean"), esp.empreintes_livraisons()
        manques = []
        if registre_requis and not e_reg:
            manques.append("le registre OCEAN")
        if livraisons_requises and not e_liv:
            manques.append("au moins un fichier de livraison")
        if manques:
            raise Manque(manques)
        liv = (memo("livraisons", e_liv, calcul=lambda: sources.charger_livraisons(esp.livraisons()))
               if e_liv else sources.livraisons_vides())
        if e_reg:
            feuille = feuille_registre(esp)
            reg = memo("registre", e_reg, feuille,
                       calcul=lambda: sources.charger_registre(esp.octets("ocean"), feuille))
            plantations = memo("plantations", e_reg, calcul=lambda: sources.plantations_du_registre(esp.octets("ocean")))
            reg_nom = f"{esp.nom('ocean')} [{feuille}]"
        else:
            reg, plantations, reg_nom, feuille = sources.registre_vide(), {}, "", None
        cle = ("fs", e_reg, feuille, e_liv)
        liv_nom = f"{len(e_liv)} fichier(s)" if e_liv else ""
        nom = (reg_nom or "sans registre") + (f" + {len(e_liv)} fichier(s) de livraison" if e_liv else "")
        classeur = None
    sans_code = list(liv.attrs.get("sans_code", []))
    ignores = list(liv.attrs.get("ignores", []))
    liv = memo("rapproche", cle, calcul=lambda: sources.rapprocher(reg, sources.attribuer(liv, plantations)))
    return Source(reg, liv, nom, cle, reg_nom, liv_nom, classeur, sans_code, ignores)


def controle_livreurs(src: Source) -> pd.DataFrame:
    return memo("controle_livreurs", src.cle, calcul=lambda: cas_suivi.controler_livreurs(src.reg, src.liv))


def livre_vs_estimation(src: Source) -> dict:
    def calcul():
        table = cas_traca.construire(src.reg, src.liv, (), (), False)["table"]
        tot = stt.totals(table)
        taux = pd.to_numeric(table["% LIV"], errors="coerce")
        return {"taux": tot["% LIV"], "alerte": int((taux >= stt.SEUIL).sum()), "depasse": int((taux > 1).sum()),
                "livre": tot["LIV TOTAL 2025-2026 (Kg)"], "estimation": tot["Estimation (Kg)"]}
    return memo("livre_vs_estimation", src.cle, calcul=calcul)
