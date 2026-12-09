"""Contrôle de conformité du registre OCEAN aux référentiels RA et Fairtrade.

Exécution : python -m traca.application.conformite [OCEAN.xlsx RA.xlsx FT.xlsx [sortie.xlsx]]"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd

from traca.domaine.conformite import (Comparaison, codes_absents, comparer, comparer_nombres, planteurs_absents,
                                      retraits_registre)
from traca.infrastructure import fichiers
from traca.infrastructure.excel.conformite import (exporter_conformite, exporter_tableaux, lire_onglets,
                                                   trouver_colonne)
from traca.infrastructure.excel.suppression_lignes import supprimer_lignes

TELECHARGEMENTS = Path.home() / "Downloads"
PROJET = Path(__file__).resolve().parents[2]
FICHIERS_DEFAUT = {
    "OCEAN": TELECHARGEMENTS / "CI_ECAM_Meagui_FT_RA_26-27_nouveau (1).xlsx",
    "RA": TELECHARGEMENTS / "Registre_RA_26-27_ECAM_actualisé_audit_ cool (1) (1).xlsx",
    "FT": PROJET / "Registre_Fairtrade_26-27_provisoire.xlsx",
}
FICHIERS_DU_POSTE = {"OCEAN": fichiers.fichiers_registre_ocean, "RA": fichiers.fichiers_registre_ra,
                     "FT": fichiers.fichiers_fairtrade}


@dataclass(frozen=True)
class Colonne:
    source: str            # OCEAN, RA ou FT
    onglet: str
    ligne_entete: int
    colonne: str           # début de l'en-tête (accents, espaces et casse ignorés)


@dataclass(frozen=True)
class Verification:
    nom: str               # nom de l'onglet du rapport
    libelle: str           # libellé court (page)
    explication: str
    ocean: Colonne
    ref: Colonne
    nombres: bool = False  # True : nombre de plantations par planteur (et non présence des codes)

    @property
    def referentiel(self) -> str:
        return self.ref.source


OC_PLANTEURS = Colonne("OCEAN", "Per farmer", 1, "Farmer Code")
OC_PLANTATIONS = Colonne("OCEAN", "Per farm", 1, "Code Plantation")
OC_PLANTATIONS_PARENT = Colonne("OCEAN", "Per farm", 1, "Code Producteur")
RA_EXPLOITATION = "1. l'exploitation agricole"
RA_UNITE = "3. Unité agricole"

VERIFICATIONS = [
    Verification("RA-Planteurs", "RA · planteurs",
                 "RA-A : Farmer Code (OCEAN « Per farmer ») présent dans « 1. Identifiant interne unique "
                 "d'exploitation agricole » (RA, onglet 1).",
                 OC_PLANTEURS, Colonne("RA", RA_EXPLOITATION, 2, "1. Identifiant interne unique")),
    Verification("RA-Plantations", "RA · plantations",
                 "RA-B : Code Plantation (OCEAN « Per farm ») présent dans « 2. Identifiant d'unité agricole » "
                 "(RA, onglet 3). Aucun doublon autorisé.",
                 OC_PLANTATIONS, Colonne("RA", RA_UNITE, 2, "2. Identifiant d'unite agricole")),
    Verification("RA-Nb unités par planteur", "RA · toutes les unités agricoles",
                 "RA-B « toutes les unités » : nombre de plantations par planteur dans OCEAN (« Per farm », "
                 "Code Producteur) contre nombre d'unités dans le RA (onglet 3, colonne 1). Seuls les écarts "
                 "sont listés.",
                 OC_PLANTATIONS_PARENT, Colonne("RA", RA_UNITE, 2, "1. Identifiant interne unique"), nombres=True),
    Verification("FT-Planteurs", "FT · planteurs",
                 "FT-A : Farmer Code (OCEAN « Per farmer ») présent dans « CODE DES MEMBRES » (FT, onglet "
                 "Producteurs).",
                 OC_PLANTEURS, Colonne("FT", "Producteurs", 3, "CODE DES MEMBRES")),
    Verification("FT-Plantations", "FT · plantations",
                 "FT-B : Code Plantation (OCEAN « Per farm ») présent dans « CODE PLANTATION » (FT, onglet "
                 "Plantations).",
                 OC_PLANTATIONS, Colonne("FT", "Plantations", 1, "CODE PLANTATION")),
]
PAR_NOM = {v.nom: v for v in VERIFICATIONS}


@dataclass
class Resultat:
    verifications: list[Verification]
    synthese: pd.DataFrame                 # une ligne par vérification de présence
    sources: pd.DataFrame                  # fichiers, onglets et colonnes lus
    comparaisons: dict[str, Comparaison] = field(default_factory=dict)
    ecarts_unites: pd.DataFrame | None = None
    absents: pd.DataFrame | None = None    # planteurs OCEAN absents à la fois des référentiels contrôlés
    retraits: pd.DataFrame | None = None   # planteurs à retirer du nouveau registre (absents + sans plantation)
    plantations_retirees: list[int] = field(default_factory=list)  # lignes Excel de « Per farm »
    onglets_ocean: dict[str, str] = field(default_factory=dict)    # {« planteurs »|« plantations »: titre exact}


def _lecteur(sources: dict[str, bytes | Path], noms: dict[str, str]):
    cache: dict[tuple, object] = {}
    lus: list[dict] = []

    def lire(c: Colonne) -> pd.Series:
        cle = (c.source, c.onglet, c.ligne_entete)
        if cle not in cache:
            cache[cle] = lire_onglets(sources[c.source], {c.onglet: c.ligne_entete})[c.onglet]
        f = cache[cle]
        nom = trouver_colonne(f.tableau.columns, c.colonne)
        info = {"Source": c.source, "Fichier": noms[c.source], "Onglet": f.titre,
                "Ligne d'en-tête": f.ligne_entete, "Colonne": nom.replace("\n", " "),
                "Lignes lues": len(f.tableau)}
        if info not in lus:
            lus.append(info)
        return f.tableau[nom]

    def feuille(c: Colonne) -> tuple[pd.DataFrame, str, str]:
        lire(c)
        f = cache[(c.source, c.onglet, c.ligne_entete)]
        return f.tableau, trouver_colonne(f.tableau.columns, c.colonne), f.titre

    return lire, feuille, lus


def sources_necessaires(noms_verifs: list[str]) -> list[str]:
    """Sources (OCEAN, RA, FT) dont les vérifications choisies ont besoin."""
    besoins = {"OCEAN"} | {PAR_NOM[n].referentiel for n in noms_verifs}
    return [s for s in ("OCEAN", "RA", "FT") if s in besoins]


def controler(sources: dict[str, bytes | Path] | None = None, noms: dict[str, str] | None = None,
              verifications: list[str] | None = None) -> Resultat:
    """sources : {OCEAN|RA|FT: octets ou chemin} (fichiers par défaut sinon) ; verifications : noms
    (toutes par défaut). Les fichiers sources ne sont que lus."""
    sources = {**FICHIERS_DEFAUT, **(sources or {})}
    noms = {s: (noms or {}).get(s) or (Path(v).name if not isinstance(v, bytes) else s) for s, v in sources.items()}
    choisies = [PAR_NOM[n] for n in (verifications or [v.nom for v in VERIFICATIONS])]
    lire, feuille, lus = _lecteur(sources, noms)
    res = Resultat(choisies, pd.DataFrame(), pd.DataFrame())
    lignes = []
    for v in choisies:
        if v.nombres:
            res.ecarts_unites = comparer_nombres(lire(v.ocean), lire(v.ref))
            continue
        comp = comparer(lire(v.ocean), lire(v.ref))
        res.comparaisons[v.nom] = comp
        lignes.append({"Vérification": v.nom, **comp.synthese})
    res.synthese = pd.DataFrame(lignes)
    if res.ecarts_unites is not None and not res.synthese.empty:
        res.synthese["Planteurs avec écart du nb d'unités (RA)"] = [
            len(res.ecarts_unites) if n == "RA-Plantations" else None for n in res.synthese["Vérification"]]
    planteurs = [v for v in choisies if v.ocean == OC_PLANTEURS and not v.nombres]
    if planteurs:
        tableau, col, titre = feuille(OC_PLANTEURS)
        parents = lire(OC_PLANTATIONS_PARENT)
        absents = {v.referentiel: codes_absents(res.comparaisons[v.nom]) for v in planteurs}
        res.absents = planteurs_absents(tableau, col, absents, parents)
        res.retraits, res.plantations_retirees = retraits_registre(
            tableau, col, set.intersection(*absents.values()), "Absent du " + " et du ".join(absents), parents)
        res.onglets_ocean = {"planteurs": titre, "plantations": feuille(OC_PLANTATIONS_PARENT)[2]}
    res.sources = pd.DataFrame(lus)
    return res


def nouveau_registre(res: Resultat, ocean: bytes | Path) -> bytes:
    """Copie du registre OCEAN sans les planteurs de res.retraits (absents des référentiels, puis planteurs
    restés sans plantation) ni leurs plantations. Seuls les onglets planteurs / plantations touchés sont
    réécrits ; le reste du classeur est recopié tel quel. Le fichier source n'est pas modifié."""
    if res.retraits is None:
        raise ValueError("Aucun contrôle des planteurs : choisissez au moins une vérification « planteurs ».")
    data = ocean if isinstance(ocean, bytes) else Path(ocean).read_bytes()
    return supprimer_lignes(data, {res.onglets_ocean["planteurs"]: set(res.retraits["Ligne OCEAN"]),
                                   res.onglets_ocean["plantations"]: set(res.plantations_retirees)})


def _source_planteurs(r: dict) -> bool:
    """Ligne de res.sources qui concerne les planteurs (colonne OCEAN ou onglet planteurs d'un référentiel)."""
    if r["Source"] == "OCEAN":
        return r["Colonne"] == OC_PLANTEURS.colonne
    return r["Onglet"] in (RA_EXPLOITATION, "Producteurs")


def exporter_absents(res: Resultat, cible: str | Path | None = None) -> Path | bytes:
    """Classeur des planteurs OCEAN absents à la fois de tous les référentiels contrôlés (RA et FT) :
    Résumé + liste (lignes d'origine)."""
    a = res.absents if res.absents is not None else pd.DataFrame()
    refs = " et ".join(refs_planteurs(res)) or "référentiels"
    resume = pd.DataFrame(
        [{"Indicateur": f"Planteurs OCEAN absents à la fois du {refs}", "Valeur": len(a)}]
        + [{"Indicateur": f"Absents du {v.referentiel}, qu'ils soient ou non dans l'autre référentiel",
            "Valeur": res.comparaisons[v.nom].synthese["Absents du référentiel"]}
           for v in res.verifications if v.ocean == OC_PLANTEURS and not v.nombres]
        + ([{"Indicateur": "Sans aucune plantation dans OCEAN",
             "Valeur": int((a["Plantations dans OCEAN"] == 0).sum())}] if "Plantations dans OCEAN" in a else [])
        + [{"Indicateur": f"Fichier {r['Source']}", "Valeur": f"{r['Fichier']} · {r['Onglet']} · {r['Colonne']}"}
           for r in res.sources.to_dict("records") if _source_planteurs(r)])
    return exporter_tableaux(cible, [
        ("Résumé", f"Planteurs du registre OCEAN (« Per farmer ») absents à la fois du {refs} — "
                   f"{date.today():%d/%m/%Y}", resume),
        ("Planteurs absents", f"Planteurs absents à la fois du {refs}. Colonnes d'origine d'OCEAN « Per farmer » "
         "(Ligne OCEAN = ligne Excel), puis leur nombre de plantations dans « Per farm ».", a)])


def refs_planteurs(res: Resultat) -> list[str]:
    """Référentiels dont les planteurs ont été contrôlés (ex. ["RA", "FT"])."""
    return [v.referentiel for v in res.verifications if v.ocean == OC_PLANTEURS and not v.nombres]


def exporter(res: Resultat, cible: str | Path | None = None) -> Path | bytes:
    """Classeur : onglet Synthèse + un onglet par vérification. cible None → octets."""
    onglets = [(v.nom, v.explication, res.ecarts_unites if v.nombres else res.comparaisons[v.nom].anomalies)
               for v in res.verifications]
    synthese = res.synthese
    if synthese.empty and res.ecarts_unites is not None:
        synthese = pd.DataFrame([{"Vérification": "RA-Nb unités par planteur",
                                  "Planteurs avec écart du nb d'unités (RA)": len(res.ecarts_unites)}])
    return exporter_conformite(cible, synthese, onglets, res.sources)


if __name__ == "__main__":
    args = sys.argv[1:]
    chemins = dict(zip(["OCEAN", "RA", "FT"], map(Path, args[:3])))
    sortie = Path(args[3]) if len(args) > 3 else PROJET / f"Controle_OCEAN_RA_FT_{date.today():%Y-%m-%d}.xlsx"
    r = controler(chemins)
    fichier = exporter(r, sortie)
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(r.sources.to_string(index=False))
        print(r.synthese.T.to_string())
    print("Écarts du nombre d'unités :", len(r.ecarts_unites))
    print("Fichier :", fichier)
