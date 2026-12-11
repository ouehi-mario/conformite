"""Feuille « SUIVI TRACA 25-26 » : lecture d'une feuille existante (ordre des lots, saisies)
et export Excel identique à l'original (formules, mises en forme)."""

from __future__ import annotations

import io
import warnings

import openpyxl
import pandas as pd
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from traca.domaine.suivi_traca import (BASE_COLS, CONTROLE_COL, EXPLICATION, FLAT_BASE, SHEET_NAME, SOUS_COLS,
                                       TITRE, Layout, est_signale, lot_col, totals)

warnings.filterwarnings("ignore", message="Conditional Formatting extension", module="openpyxl")


def read_layout(data: bytes) -> Layout | None:
    """Lit l'ordre des lots et les saisies manuelles d'une feuille SUIVI TRACA existante."""
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    ws = next((w for w in wb.worksheets if w.title.strip().upper().startswith("SUIVI TRACA")), None)
    if ws is None:
        return None
    lay = Layout(titre=str(ws["B1"].value or TITRE))
    sous = {c: str(ws.cell(7, c).value or "").strip().upper() for c in range(1, ws.max_column + 1)}
    blocs = []  # (col DATE, lot)
    for c in range(1, ws.max_column + 1):
        v = ws.cell(5, c).value
        if v not in (None, "") and sous.get(c) == "DATE":
            lot = str(v).strip()
            if lot.endswith(".0"):
                lot = lot[:-2]
            blocs.append((c, lot))
            lay.lots.append(lot)
    col_code = next((c for c in range(1, 30) if str(ws.cell(6, c).value or "").strip().upper() == "CODE PLANTEUR"), 1)
    col_obs = next((c for c in range(1, 30) if str(ws.cell(6, c).value or "").strip().upper() == "OBSERVATION"), None)
    col_liv = next((c for c in range(1, 30)
                    if str(ws.cell(6, c).value or "").strip().upper() == "CODE PLANTEUR LIVRAISON"), None)
    for r in range(8, ws.max_row + 1):
        code = str(ws.cell(r, col_code).value or "").strip().upper()
        if (not code or code == "-") and col_liv:  # producteur hors registre : code de la livraison
            code = str(ws.cell(r, col_liv).value or "").strip().upper()
        if not code or code == "-":
            continue
        if col_obs and str(ws.cell(6, col_obs + 1).value or "").strip().upper() in ("", "NOTE"):
            note = ws.cell(r, col_obs + 1).value
            if note not in (None, ""):
                lay.notes[code] = str(note)
        for c, lot in blocs:
            sacs, ba = ws.cell(r, c + 2).value, ws.cell(r, c + 3).value
            if sacs not in (None, "") or ba not in (None, ""):
                lay.saisies[(code, lot)] = {"sacs": sacs, "ba": ba}
    return lay


def to_excel(table: pd.DataFrame, lots: list[str], ind: dict, titre: str = TITRE) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = SHEET_NAME

    thin = Side(style="thin", color="FFBFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    f_bleu = PatternFill("solid", fgColor="FFDDEBF7")
    f_vert = PatternFill("solid", fgColor="FFE2EFDA")
    f_jaune = PatternFill("solid", fgColor="FFFFFF00")
    f_gris = PatternFill("solid", fgColor="FFF2F2F2")
    f_creme = PatternFill("solid", fgColor="FFFFFBEA")
    f_total = PatternFill("solid", fgColor="FF00B050")
    num = '#,##0;\\-#,##0;"-"'

    # Ligne 1-3 : titre, explication, indicateurs
    ws["B1"] = titre
    ws["B1"].font = Font(bold=True, size=18)
    ws.merge_cells("B2:J3")
    ws["B2"] = EXPLICATION
    ws["B2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws["B2"].font = Font(size=9, italic=True)
    for ref, rng, label, val, fmt in (
            ("K2", "K2:L2", "Producteurs livreurs HORS REGISTRE", ind["hors_producteurs"], num),
            ("N2", "N2:O2", "Poids livré hors registre (Kg)", ind["hors_poids"], num),
            ("R2", "R2:T2", "Écart Livraison - Suivi (Kg)", ind["ecart"], num),
            ("V2", "V2:X2", "Lignes Farm_ID ≠ code planteur", ind["lignes_incoherentes"], num),
            ("K3", "K3:L3", "Lignes de livraison hors registre", ind["hors_lignes"], num),
            ("N3", "N3:O3", "Codes en double dans le Registre", ind["doublons_registre"], num)):
        ws.merge_cells(rng)
        ws[ref] = label
        ws[ref].font = Font(bold=True, size=9)
        ws[ref].fill = f_gris
        ws[ref].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        vcell = ws.cell(ws[ref].row, ws[rng.split(":")[1]].column + 1, val)
        vcell.font = Font(bold=True, color="FFFFFFFF" if val else "FF000000")
        vcell.alignment = center
        vcell.number_format = fmt
        if val:
            vcell.fill = PatternFill("solid", fgColor="FFC00000")
    ws.merge_cells("R3:Y3")
    ws["R3"] = ind["statut"]
    ws["R3"].font = Font(bold=True, color="FFFFFFFF" if ind["statut"].startswith("À") else "FF006100")
    ws["R3"].fill = PatternFill("solid", fgColor="FFC00000" if ind["statut"].startswith("À") else "FFC6EFCE")
    ws["R3"].alignment = center

    # Ligne 5-7 : en-têtes
    n_base = len(BASE_COLS)
    for c, (titre_col, sous) in enumerate(BASE_COLS, start=1):
        cell = ws.cell(6, c, titre_col)
        cell.font = Font(bold=True, size=10)
        cell.alignment = center
        cell.border = border
        cell.fill = f_vert if c in (2, 3) else f_bleu
        if sous:
            s = ws.cell(7, c, sous)
            s.font = Font(bold=True, size=9)
            s.alignment = center
            s.fill = f_gris
            s.border = border
        else:
            ws.merge_cells(start_row=6, start_column=c, end_row=7, end_column=c)
    ws.merge_cells(start_row=6, start_column=8, end_row=6, end_column=9)
    for i, lot in enumerate(lots, start=1):
        c0 = n_base + 1 + (i - 1) * 4
        ws.merge_cells(start_row=5, start_column=c0, end_row=5, end_column=c0 + 3)
        ws.merge_cells(start_row=6, start_column=c0, end_row=6, end_column=c0 + 3)
        h5 = ws.cell(5, c0, int(lot) if lot.isdigit() else lot)
        h5.font = Font(bold=True)
        h5.alignment = center
        h6 = ws.cell(6, c0, f"Chargement {i}")
        h6.font = Font(bold=True, size=10)
        h6.fill = f_jaune
        h6.alignment = center
        for k, sous in enumerate(SOUS_COLS):
            s = ws.cell(7, c0 + k, sous)
            s.font = Font(bold=True, size=9)
            s.fill = f_gris
            s.alignment = center
            s.border = border

    # Ligne 4 : totaux
    tot = totals(table)
    ws.cell(4, 6, "TOTAL")
    for name, idx in (("Sup. cacao (Ha)", 7), ("Estimation (Kg)", 8), ("NBRE DE LIVRAISON", 12),
                      ("LIV TOTAL 2025-2026 (Kg)", 13), ("RESTE A LIVRER (Kg)", 14), ("% LIV", 15),
                      ("NBRE SACS TOTAL", 17)):
        ws.cell(4, idx, tot[name])
    for i, lot in enumerate(lots, start=1):
        c0 = n_base + 1 + (i - 1) * 4
        ws.cell(4, c0 + 1, tot[lot_col(i, lot, "POIDS")])
        ws.cell(4, c0 + 2, tot[lot_col(i, lot, "NBRE SACS")])
    last_col = n_base + 4 * len(lots)
    for c in range(6, last_col + 1):
        cell = ws.cell(4, c)
        if cell.value is not None:
            cell.fill = f_total
            cell.font = Font(bold=True)
            cell.alignment = center
            cell.number_format = "0%" if c == 15 else num

    # Données
    order = list(FLAT_BASE)
    for i, lot in enumerate(lots, start=1):
        order += [lot_col(i, lot, s) for s in SOUS_COLS]
    r0 = 8
    for r, rec in enumerate(table[order].itertuples(index=False), start=r0):
        for c, v in enumerate(rec, start=1):
            if v is pd.NaT or (not isinstance(v, str) and pd.isna(v)):
                v = None
            elif isinstance(v, pd.Timestamp):
                v = v.to_pydatetime()
            cell = ws.cell(r, c, v)
            cell.font = Font(size=10 if c <= n_base else 9)
            if c in (2, 3):
                cell.fill = f_vert
                cell.alignment = Alignment(horizontal="center")
            elif c > n_base:
                k = (c - n_base - 1) % 4
                cell.alignment = Alignment(horizontal="center")
                if k == 0:
                    cell.number_format = "dd/mm/yyyy"
                elif k == 1:
                    cell.number_format = num
                else:
                    cell.fill = f_creme
            if c == 11:
                cell.number_format = "dd/mm/yyyy"
            elif c in (7,):
                cell.number_format = "0.0000"
            elif c in (8, 9, 13, 14, 17):
                cell.number_format = num
            elif c == 15:
                cell.number_format = "0%"
    last_row = r0 + len(table) - 1

    # Contrôle C : code planteur de livraison absent du registre -> cellule C en rouge + feuille de détail
    if CONTROLE_COL in table:
        f_rouge = PatternFill("solid", fgColor="FFFFC7CE")
        signales = []
        for r, (ctrl, rec) in enumerate(zip(table[CONTROLE_COL], table.itertuples(index=False)), start=r0):
            if est_signale(ctrl):
                c3 = ws.cell(r, 3)
                c3.fill = f_rouge
                c3.font = Font(size=10, bold=True, color="FF9C0006")
                signales.append(r)
        if signales:
            ws2 = wb.create_sheet("Contrôle code livraison")
            cols = ["CODE PLANTEUR LIVRAISON", CONTROLE_COL, "CODE PLANTEUR", "CODE PLANTATION (Livraison)",
                    "NOMS", "LIV TOTAL 2025-2026 (Kg)", "NBRE DE LIVRAISON"]
            ws2.append(cols)
            for c in ws2[1]:
                c.font = Font(bold=True)
                c.fill = f_bleu
            sub = table[table[CONTROLE_COL].map(est_signale)]
            for rec in sub[cols].itertuples(index=False):
                ws2.append(list(rec))
            for k, w in zip("ABCDEFG", (24, 48, 15, 24, 34, 18, 12)):
                ws2.column_dimensions[k].width = w

    # Mises en forme conditionnelles identiques
    if len(table):
        ws.conditional_formatting.add(f"O{r0}:O{last_row}",
                                      CellIsRule(operator="greaterThanOrEqual", formula=["0.7"],
                                                 font=Font(bold=True, color="FFC00000")))
        ws.conditional_formatting.add(
            f"P{r0}:P{last_row}",
            FormulaRule(formula=[f'OR(ISNUMBER(SEARCH("Hors registre",P{r0})),ISNUMBER(SEARCH("incohérent",P{r0})))'],
                        font=Font(color="FF9C5700"), fill=PatternFill("solid", bgColor="FFFFEB9C")))

    # Largeurs, hauteurs, volets, filtre
    widths = {"A": 13, "B": 15, "C": 14, "D": 34, "E": 7, "F": 11, "G": 10, "H": 14, "I": 11, "J": 18,
              "K": 12, "L": 10, "M": 13, "N": 13, "O": 8, "P": 22, "Q": 16}
    for k, w in widths.items():
        ws.column_dimensions[k].width = w
    for i in range(len(lots)):
        c0 = n_base + 1 + i * 4
        for k, w in enumerate((10.4, 9, 8, 9)):
            ws.column_dimensions[get_column_letter(c0 + k)].width = w
    ws.row_dimensions[1].height = 26
    ws.row_dimensions[2].height = 24
    ws.row_dimensions[6].height = 30
    ws.freeze_panes = "E8"
    ws.auto_filter.ref = f"A7:{get_column_letter(last_col)}{max(last_row, 8)}"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
