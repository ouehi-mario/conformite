"""Fichiers Excel présents sur le poste (dossier du projet, Téléchargements, dossier choisi)."""

from __future__ import annotations

from pathlib import Path

# dossier du projet (là où se trouvent app.py et les classeurs de travail)
RACINE = Path(__file__).resolve().parents[2]
FICHIER_SAISIES = RACINE / "saisies_suivi_traca.json"


def classeurs_oceantrace() -> list[Path]:
    """Classeurs OceanTrace*.xlsm / .xlsx du dossier du projet et du dossier Téléchargements."""
    out = []
    for d in (RACINE, Path.home() / "Downloads"):
        if d.is_dir():
            out += sorted(d.glob("OceanTrace*.xls[mx]"))
    return out


def fichiers_excel(dossier: Path) -> list[Path]:
    """Fichiers .xlsx / .xlsm d'un dossier (sans les fichiers temporaires « ~$ » d'Excel)."""
    return [p for p in sorted(Path(dossier).glob("*.xls[xm]")) if not p.name.startswith("~$")]


def lire_fichiers(chemins: list[Path]) -> list[tuple[str, bytes]]:
    return [(p.name, p.read_bytes()) for p in chemins]


def registres_a_remplir() -> list[Path]:
    """Classeurs .xlsx du dossier du projet, sans les fichiers déjà remplis."""
    return sorted(p for p in RACINE.glob("*.xlsx")
                  if "rempli" not in p.name.lower() and not p.name.startswith("~$"))


def fichiers_gmr() -> list[Path]:
    """Registres des membres du groupe RA (GMR*.xlsx) du dossier du projet et des Téléchargements."""
    out = []
    for d in (RACINE, Path.home() / "Downloads"):
        if d.is_dir():
            out += [p for p in sorted(d.glob("GMR*.xls[xm]")) if not p.name.startswith("~$")]
    return out


def _cherche(*motifs: str) -> list[Path]:
    """Fichiers du dossier du projet et des Téléchargements correspondant à l'un des motifs
    (sans les fichiers temporaires « ~$ » d'Excel ni les doublons)."""
    out: list[Path] = []
    for d in (RACINE, Path.home() / "Downloads"):
        if d.is_dir():
            for m in motifs:
                out += [p for p in sorted(d.glob(m)) if not p.name.startswith("~$") and p not in out]
    return out


def fichiers_fairtrade() -> list[Path]:
    """Registres Fairtrade (*Fairtrade*.xlsx) du dossier du projet et des Téléchargements."""
    return _cherche("*[Ff]airtrade*.xls[xm]")


def fichiers_registre_ocean() -> list[Path]:
    """Registres OCEAN (CI_*.xlsx : onglets « Per farm » / « Per farmer »)."""
    return _cherche("CI_*.xls[xm]")


def fichiers_registre_ra() -> list[Path]:
    """Registres Rainforest Alliance (Registre_RA*.xlsx, GMR*.xlsx)."""
    return _cherche("Registre_RA*.xls[xm]", "*_RA_*registre*.xls[xm]", "GMR*.xls[xm]")


def fichiers_reference_ocean() -> list[Path]:
    """Modèles de référence du registre OCEAN (REFERENCE*REGISTRE*.xlsx)."""
    return _cherche("REFERENCE*REGISTRE*.xls[xm]")
