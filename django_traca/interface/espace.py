"""Espace de travail d'un navigateur : les fichiers chargés, gardés sur le disque d'une page à l'autre.

Chaque navigateur a son propre dossier (django_traca/espaces/<identifiant>), désigné par un cookie de session
signé : l'identifiant n'apparaît jamais dans l'URL. Les fichiers déposés sont des copies : les fichiers
d'origine (imports ou fichiers du poste) ne sont jamais modifiés. Un espace inutilisé depuis 3 jours est
supprimé."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import time
from pathlib import Path

from django.conf import settings

from traca.application import completion, sources
from traca.application.conformite import FICHIERS_DU_POSTE

ID_RE = re.compile(r"^[A-Za-z0-9_-]{20,64}$")
DUREE_VIE = 3 * 24 * 3600

# Rôles des fichiers de la campagne : (titre, contenu attendu, fichiers trouvés sur le poste)
ROLES = {
    "ocean": ("Registre OCEAN", "onglets « Per farmer » et « Per farm »", FICHIERS_DU_POSTE["OCEAN"]),
    "ra": ("Référentiel RA (GMR, annexe S13)", "onglets « 1. l'exploitation agricole », « 2. Produit agricole "
           "certifié » et « 3. Unité agricole »", FICHIERS_DU_POSTE["RA"]),
    "ft": ("Référentiel Fairtrade", "onglets « Producteurs » et « Plantations »", FICHIERS_DU_POSTE["FT"]),
    "reference": ("Référence du registre", "REFERENCE_REGISTRE_OCEAN.xlsx (page « Compléter le registre »)",
                  completion.fichiers_reference),
    "oceantrace": ("Classeur OceanTrace (facultatif)", "feuilles « Registre » et « Livraison » : remplace le "
                   "registre et les fichiers de livraison si vous le choisissez comme source", sources.classeurs_du_poste),
}
A_COMPLETER = "a_completer"  # fichier propre envoyé par la page Conformité vers la page Compléter
MODE_FICHIERS, MODE_OCEANTRACE = "fichiers", "oceantrace"


class FichierRefuse(ValueError):
    """Fichier importé refusé (type, taille ou contenu) : le message est affiché tel quel."""


def nom_propre(nom: str) -> str:
    """Nom affiché : le nom du fichier seul (jamais un chemin), 120 caractères au plus."""
    nom = Path(str(nom).replace("\\", "/")).name.strip() or "fichier.xlsx"
    return nom[:120]


def verifier(nom: str, data: bytes) -> None:
    """Refuse ce qui n'est pas un vrai classeur Excel (.xlsx / .xlsm) de 50 Mo au plus. Les macros des .xlsm
    ne sont jamais exécutées : les classeurs sont seulement lus (openpyxl)."""
    if Path(nom).suffix.lower() not in (".xlsx", ".xlsm"):
        raise FichierRefuse(f"« {nom} » n'est pas un classeur Excel (.xlsx ou .xlsm).")
    if len(data) > settings.TRACA_TAILLE_MAX:
        raise FichierRefuse(f"« {nom} » dépasse 50 Mo.")
    if not data.startswith(b"PK\x03\x04"):
        raise FichierRefuse(f"« {nom} » n'est pas un classeur Excel valide (contenu illisible).")


def _empreinte(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:24]


class Espace:
    def __init__(self, ident: str):
        self.ident = ident
        self.dossier = Path(settings.DOSSIER_ESPACES) / ident
        self.dossier.mkdir(parents=True, exist_ok=True)
        self._meta_fichier = self.dossier / "meta.json"
        try:
            self.meta = json.loads(self._meta_fichier.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.meta = {}
        self.meta.setdefault("fichiers", {})
        self.meta.setdefault("livraisons", [])

    # ------------------------------------------------------------------ état
    def _ecrire(self) -> None:
        self._meta_fichier.write_text(json.dumps(self.meta, ensure_ascii=False), encoding="utf-8")

    @property
    def mode(self) -> str:
        return self.meta.get("mode", MODE_FICHIERS)

    @mode.setter
    def mode(self, valeur: str) -> None:
        self.meta["mode"] = valeur if valeur in (MODE_FICHIERS, MODE_OCEANTRACE) else MODE_FICHIERS
        self._ecrire()

    def feuille_registre(self) -> str | None:
        """Feuille choisie pour le registre OCEAN (source des pages de livraison)."""
        f = self.meta["fichiers"].get("ocean")
        return (f or {}).get("feuille")

    def choisir_feuille(self, feuille: str) -> None:
        if self.meta["fichiers"].get("ocean"):
            self.meta["fichiers"]["ocean"]["feuille"] = feuille
            self._ecrire()

    def get(self, cle: str, defaut=None):
        return self.meta.get("valeurs", {}).get(cle, defaut)

    def set(self, cle: str, valeur) -> None:
        self.meta.setdefault("valeurs", {})[cle] = valeur
        self._ecrire()

    # ------------------------------------------------------------------ fichiers à un seul exemplaire
    def a(self, role: str) -> bool:
        return role in self.meta["fichiers"]

    def nom(self, role: str) -> str | None:
        f = self.meta["fichiers"].get(role)
        return f["nom"] if f else None

    def empreinte(self, role: str) -> str | None:
        f = self.meta["fichiers"].get(role)
        return f["empreinte"] if f else None

    def taille(self, role: str) -> int:
        f = self.meta["fichiers"].get(role)
        return f.get("taille", 0) if f else 0

    def octets(self, role: str) -> bytes | None:
        f = self.meta["fichiers"].get(role)
        if not f:
            return None
        try:
            return (self.dossier / f["fichier"]).read_bytes()
        except OSError:
            return None

    def fichier(self, role: str) -> tuple[str, bytes] | None:
        data = self.octets(role)
        return (self.nom(role), data) if data is not None else None

    def deposer(self, role: str, nom: str, data: bytes) -> None:
        nom = nom_propre(nom)
        verifier(nom, data)
        (self.dossier / f"{role}.bin").write_bytes(data)
        self.meta["fichiers"][role] = {"nom": nom, "fichier": f"{role}.bin", "empreinte": _empreinte(data),
                                       "taille": len(data)}
        self._ecrire()

    def oublier(self, role: str) -> None:
        f = self.meta["fichiers"].pop(role, None)
        if f:
            (self.dossier / f["fichier"]).unlink(missing_ok=True)
            self._ecrire()

    # ------------------------------------------------------------------ fichiers de livraison
    def livraisons_noms(self) -> list[str]:
        return [f["nom"] for f in self.meta["livraisons"]]

    def empreintes_livraisons(self) -> tuple[str, ...]:
        return tuple(f["empreinte"] for f in self.meta["livraisons"])

    def livraisons(self) -> list[tuple[str, bytes]]:
        out = []
        for f in self.meta["livraisons"]:
            try:
                out.append((f["nom"], (self.dossier / f["fichier"]).read_bytes()))
            except OSError:
                continue
        return out

    def ajouter_livraison(self, nom: str, data: bytes) -> None:
        """Ajoute un fichier de livraison ; un fichier de même nom est remplacé."""
        nom = nom_propre(nom)
        verifier(nom, data)
        self.meta["livraisons"] = [f for f in self.meta["livraisons"] if f["nom"] != nom]
        fichier = f"liv_{secrets.token_hex(6)}.bin"
        (self.dossier / fichier).write_bytes(data)
        self.meta["livraisons"].append({"nom": nom, "fichier": fichier, "empreinte": _empreinte(data)})
        self._ecrire()

    def retirer_livraisons(self) -> None:
        for f in self.meta["livraisons"]:
            (self.dossier / f["fichier"]).unlink(missing_ok=True)
        self.meta["livraisons"] = []
        self._ecrire()

    @property
    def fichier_saisies(self) -> Path:
        return self.dossier / "saisies_suivi_traca.json"


def _purger() -> None:
    """Supprime les espaces inutilisés depuis DUREE_VIE."""
    racine = Path(settings.DOSSIER_ESPACES)
    if not racine.exists():
        return
    limite = time.time() - DUREE_VIE
    for d in racine.iterdir():
        try:
            if d.is_dir() and ID_RE.match(d.name) and (d / "meta.json").stat().st_mtime < limite:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            continue


def espace_de(request) -> Espace:
    """Espace du navigateur (créé à la première visite)."""
    ident = request.session.get("espace")
    if not isinstance(ident, str) or not ID_RE.match(ident):
        _purger()
        ident = secrets.token_urlsafe(24)
        request.session["espace"] = ident
    esp = Espace(ident)
    if not esp._meta_fichier.exists():
        esp._ecrire()
    else:
        esp._meta_fichier.touch()
    return esp


def fichiers_du_poste(role: str) -> list[Path]:
    """Fichiers trouvés sur le poste pour un rôle (en local seulement, jamais sur un serveur)."""
    if not sources.poste_local() or role not in ROLES:
        return []
    try:
        return list(ROLES[role][2]())
    except OSError:
        return []
