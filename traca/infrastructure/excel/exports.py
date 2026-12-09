"""Exports Excel simples des tableaux affichés (registre, livraisons, contrôle registre)."""

from __future__ import annotations

import io

import pandas as pd


def _largeurs(ws, maxi: int) -> None:
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(
            max(10, max(len(str(c.value or "")) for c in col[:300]) + 2), maxi)


def exporter_registre(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        df.to_excel(xw, sheet_name="Registre", index=False)
        ws = xw.sheets["Registre"]
        ws.freeze_panes = "C2"
        ws.auto_filter.ref = ws.dimensions
        _largeurs(ws, 40)
    return buf.getvalue()


def exporter_livraisons(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl", datetime_format="dd/mm/yyyy") as xw:
        df.drop(columns=["Lot"]).to_excel(xw, sheet_name="Livraison", index=False)
        ws = xw.sheets["Livraison"]
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        _largeurs(ws, 36)
    return buf.getvalue()


def exporter_controle_registre(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl", datetime_format="dd/mm/yyyy") as xw:
        df.to_excel(xw, sheet_name="Controle registre", index=False)
        ws = xw.sheets["Controle registre"]
        ws.freeze_panes = "B2"
        ws.auto_filter.ref = ws.dimensions
        _largeurs(ws, 45)
    return buf.getvalue()


def exporter_hors_registre(producteurs: pd.DataFrame, lignes: pd.DataFrame, resume: list[tuple[str, object]]) -> bytes:
    """Classeur « hors registre » : résumé, producteurs absents du registre, détail de leurs livraisons."""
    from openpyxl.styles import Font, PatternFill

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl", datetime_format="dd/mm/yyyy") as xw:
        pd.DataFrame(resume, columns=["Indicateur", "Valeur"]).to_excel(xw, sheet_name="Résumé", index=False)
        producteurs.to_excel(xw, sheet_name="Producteurs hors registre", index=False)
        lignes.to_excel(xw, sheet_name="Livraisons hors registre", index=False)
        for nom, ws in xw.sheets.items():
            for c in ws[1]:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor="C0504D")
            if nom != "Résumé":
                ws.freeze_panes = "B2"
                ws.auto_filter.ref = ws.dimensions
            _largeurs(ws, 45)
        for c in xw.sheets["Livraisons hors registre"]["F"][1:]:  # Poids (kg)
            c.number_format = "#,##0"
    return buf.getvalue()


def exporter_sans_livraison(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        df.to_excel(xw, sheet_name="Sans livraison", index=False)
        ws = xw.sheets["Sans livraison"]
        ws.freeze_panes = "B2"
        ws.auto_filter.ref = ws.dimensions
        _largeurs(ws, 40)
    return buf.getvalue()
