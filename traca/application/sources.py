"""Cas d'usage : charger les données (classeur OceanTrace, registre, fichiers de livraison)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from traca.domaine.livraisons import prepare_livraison, rapprocher_codes
from traca.domaine.registre import prepare_registre
from traca.infrastructure import fichiers
from traca.infrastructure.excel import lecture


def charger_oceantrace(data: bytes) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Classeur OceanTrace complet : (registre, livraisons)."""
    return lecture.load_oceantrace(data)


def charger_registre(data: bytes, feuille: str | None = None) -> pd.DataFrame:
    return lecture.load_registre_file(data, feuille)


def charger_livraisons(fichiers_livraison: list[tuple[str, bytes]]) -> pd.DataFrame:
    """Fichiers de livraison (un par lot) concaténés ; liv.attrs : « ignores », « sans_code »."""
    return lecture.load_livraison_files(list(fichiers_livraison))


def feuilles(data: bytes) -> list[str]:
    return lecture.sheet_names(data)


def feuille_registre_par_defaut(noms: list[str]) -> str:
    return lecture.default_registre_sheet(noms)


def est_un_registre(data: bytes) -> bool:
    try:
        return lecture.looks_like_registre(data)
    except Exception:  # noqa: BLE001 - fichier illisible : ce n'est pas un registre
        return False


def registre_vide() -> pd.DataFrame:
    return prepare_registre(pd.DataFrame())


def livraisons_vides() -> pd.DataFrame:
    return prepare_livraison(pd.DataFrame())


def rapprocher(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Codes livrés écrits autrement qu'au registre (espace, tiret, zéro) -> code du registre."""
    return rapprocher_codes(reg, liv)


def poste_local() -> bool:
    """Faux sur Streamlit Community Cloud : seuls les imports sont proposés."""
    return fichiers.poste_local()


def classeurs_du_poste() -> list[Path]:
    return fichiers.classeurs_oceantrace()


def lire_fichier(chemin: str | Path) -> bytes:
    return Path(chemin).read_bytes()


def livraisons_du_dossier(dossier: str | Path) -> list[tuple[str, bytes]] | None:
    """Fichiers Excel d'un dossier de livraisons ; None si le dossier n'existe pas (ou hors poste)."""
    if not fichiers.poste_local() or not Path(dossier).is_dir():
        return None
    return fichiers.lire_fichiers(fichiers.fichiers_excel(Path(dossier)))
