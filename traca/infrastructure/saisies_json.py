"""Saisies manuelles du SUIVI TRACA (NBRE SACS, N° BA) gardées dans un fichier JSON sur le poste."""

from __future__ import annotations

import json
from pathlib import Path


def charger_saisies(chemin: Path) -> dict[tuple[str, str], dict]:
    """{(code planteur, lot): {"sacs": …, "ba": …}} ; vide si le fichier est absent ou illisible."""
    try:
        raw = json.loads(Path(chemin).read_text(encoding="utf-8"))
        return {tuple(k.split("|", 1)): v for k, v in raw.items()}
    except (OSError, ValueError):
        return {}


def enregistrer_saisies(chemin: Path, saisies: dict[tuple[str, str], dict]) -> None:
    data = {f"{c}|{l}": v for (c, l), v in saisies.items() if v.get("sacs") not in (None, "") or v.get("ba")}
    Path(chemin).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
