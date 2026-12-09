"""Nouveau registre au format de la référence : le classeur de référence (modèle vide) est rempli avec les
données, sous ses en-têtes et dans l'ordre de ses colonnes. La mise en forme du modèle (en-têtes,
listes déroulantes, mises en forme conditionnelles) est gardée ; le filtre couvre les lignes écrites."""

from __future__ import annotations

import io

import openpyxl
import pandas as pd
from openpyxl.utils import get_column_letter


def _valeur(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if hasattr(v, "item"):  # nombres numpy
        return v.item()
    return v


def remplir_reference(reference: bytes, tables: dict[str, pd.DataFrame]) -> bytes:
    """tables : {nom exact de l'onglet de la référence: tableau dont les colonnes sont les en-têtes de la
    référence (dans l'ordre)}. Les onglets de la référence sans tableau restent tels quels."""
    wb = openpyxl.load_workbook(io.BytesIO(reference))
    for titre, df in tables.items():
        ws = wb[titre]
        entetes = [c.value for c in ws[1]]
        positions = {h: i + 1 for i, h in enumerate(entetes) if h is not None}
        for r, row in enumerate(df.itertuples(index=False), start=2):
            for h, v in zip(df.columns, row):
                if h in positions:
                    ws.cell(r, positions[h], _valeur(v))
        derniere = max(positions.values(), default=1)
        ws.auto_filter.ref = f"A1:{get_column_letter(derniere)}{max(len(df) + 1, 1)}"
        ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
