"""Cas d'usage : feuille « SUIVI TRACA 25-26 » (construction, saisies manuelles, export Excel)."""

from __future__ import annotations

import pandas as pd

from traca.domaine import suivi_traca as stt
from traca.infrastructure import saisies_json
from traca.infrastructure.excel import suivi_traca as excel_traca
from traca.infrastructure.fichiers import FICHIER_SAISIES


def lire_mise_en_page(data: bytes | None) -> tuple[tuple, tuple, dict, str]:
    """Ordre des lots, notes, saisies et titre d'une feuille SUIVI TRACA existante dans le classeur."""
    lay = excel_traca.read_layout(data) if data else None
    if lay is None:
        return (), (), {}, stt.TITRE
    return tuple(lay.lots), tuple(lay.notes.items()), lay.saisies, lay.titre


def construire(reg: pd.DataFrame, liv: pd.DataFrame, lots: tuple, notes: tuple, ajouter: bool) -> dict:
    lay = stt.Layout(lots=list(lots), notes=dict(notes))
    return stt.build(reg, liv, lay, ajouter_manquants=ajouter)


def charger_saisies() -> dict[tuple[str, str], dict]:
    return saisies_json.charger_saisies(FICHIER_SAISIES)


def enregistrer_saisies(saisies: dict[tuple[str, str], dict]) -> None:
    saisies_json.enregistrer_saisies(FICHIER_SAISIES, saisies)


def exporter(table: pd.DataFrame, lots: list[str], ind: dict, titre: str = stt.TITRE) -> bytes:
    return excel_traca.to_excel(table, lots, ind, titre)
