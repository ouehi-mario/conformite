"""Lecture et export du registre des membres du groupe Rainforest Alliance (GMR, annexe S13).

Les onglets sont repérés par leur numéro (« 1. … », « 2. … », « 3. … ») et les colonnes par le numéro
qui commence leur en-tête (« 1. Identifiant… », « 6. Superficie… ») : la lecture fonctionne avec le
modèle français comme avec le modèle anglais (« 1. Group member »…). Les colonnes sans numéro
(validations automatiques, colonnes ajoutées) sont ignorées."""

from __future__ import annotations

import io
import re

import openpyxl
import pandas as pd
from openpyxl.styles import Font, PatternFill

from traca.domaine.gmr import COLS_EXPLOITATION, COLS_PRODUIT, COLS_UNITE
from traca.infrastructure.excel.feuilles import FeuilleOrigine, extraire_onglets, lire_feuille

_NUM = re.compile(r"^\s*(\d+)\s*[.,]")  # « 4. Superficie » ou « 4, Superficie » selon les registres
ONGLETS = {1: COLS_EXPLOITATION, 2: COLS_PRODUIT, 3: COLS_UNITE}


def _onglet(wb, numero: int):
    return next((ws for ws in wb.worksheets if _NUM.match(ws.title) and int(_NUM.match(ws.title).group(1)) == numero),
                None)


def _lire_onglet(ws, colonnes: dict[int, str]) -> pd.DataFrame:
    """Tableau de l'onglet : ligne d'en-tête = première ligne (parmi les 10 premières) dont la
    1re cellule commence par « 1. »."""
    lignes = ws.iter_rows(values_only=True)
    entete, n = None, 0
    for n, row in enumerate(lignes, start=1):
        if row and row[0] is not None and _NUM.match(str(row[0])) and _NUM.match(str(row[0])).group(1) == "1":
            entete = row
            break
        if n >= 10:
            break
    if entete is None:
        raise ValueError(f"Onglet « {ws.title} » : ligne d'en-tête « 1. Identifiant… » introuvable.")
    index = {}
    for i, h in enumerate(entete):
        m = _NUM.match(str(h)) if h is not None else None
        if m and int(m.group(1)) in colonnes and colonnes[int(m.group(1))] not in index.values():
            index[i] = colonnes[int(m.group(1))]
    donnees = [[row[i] if i < len(row) else None for i in index] for row in lignes]
    df = pd.DataFrame(donnees, columns=list(index.values()), dtype=object)
    df = df.dropna(how="all")
    df["ligne_excel"] = df.index + n + 1  # numéro de ligne dans Excel, pour retrouver la saisie
    return df.reset_index(drop=True)


def est_un_gmr(data: bytes) -> bool:
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
    try:
        return all(_onglet(wb, k) is not None for k in ONGLETS)
    finally:
        wb.close()


def lire_gmr(data: bytes) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    """(exploitations, produits, unités, informations du document) — valeurs brutes, noms internes."""
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        manquants = [str(k) for k in ONGLETS if _onglet(wb, k) is None]
        if manquants:
            raise ValueError("Ce classeur n'est pas un registre des membres du groupe Rainforest Alliance : "
                             f"onglet(s) {', '.join(m + '.' for m in manquants)} introuvable(s). Onglets présents : "
                             + ", ".join(f"« {n} »" for n in wb.sheetnames))
        tableaux = [_lire_onglet(_onglet(wb, k), cols) for k, cols in ONGLETS.items()]
        infos = {"onglets": {k: _onglet(wb, k).title for k in ONGLETS}}
        couverture = next((ws for ws in wb.worksheets if "couverture" in ws.title.lower()
                           or "cover" in ws.title.lower()), None)
        if couverture is not None:
            cellules = [v for row in couverture.iter_rows(max_row=20, values_only=True) for v in row if v]
            infos["document"] = " · ".join(str(v).strip() for v in cellules[:3])
        return tableaux[0], tableaux[1], tableaux[2], infos
    finally:
        wb.close()


def exporter_gmr(feuilles: dict[str, pd.DataFrame]) -> bytes:
    """Classeur de travail : une feuille par tableau (en-têtes en gras, filtres, volets figés)."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl", datetime_format="dd/mm/yyyy") as xw:
        for nom, df in feuilles.items():
            df.to_excel(xw, sheet_name=nom[:31], index=False)
            ws = xw.sheets[nom[:31]]
            for c in ws[1]:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor="2E7D32")
            ws.freeze_panes = "B2"
            ws.auto_filter.ref = ws.dimensions
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = min(
                    max(10, max(len(str(c.value or "")) for c in col[:300]) + 2), 40)
    return buf.getvalue()


# ----------------------------------------------------------------- feuilles d'origine, sans modification
def _ligne_entete(ws) -> int:
    """Ligne d'en-tête : première ligne (parmi les 10 premières) dont la 1re cellule commence par « 1. »."""
    for n, row in enumerate(ws.iter_rows(max_row=10, values_only=True), start=1):
        if row and row[0] is not None and _NUM.match(str(row[0])) and _NUM.match(str(row[0])).group(1) == "1":
            return n
    raise ValueError(f"Onglet « {ws.title} » : ligne d'en-tête « 1. Identifiant… » introuvable.")


def lire_feuilles_origine(data: bytes) -> dict[int, FeuilleOrigine]:
    """Onglets 1, 2 et 3 restitués sans modification : en-têtes d'origine, toutes les colonnes
    (validations comprises), valeurs telles qu'Excel les affiche (résultat des formules)."""
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        return {k: lire_feuille(_onglet(wb, k), _ligne_entete(_onglet(wb, k)))
                for k in ONGLETS if _onglet(wb, k) is not None}
    finally:
        wb.close()


def extraire_feuilles(data: bytes) -> bytes:
    """Copie du classeur réduite aux onglets 1, 2 et 3 : contenu, mise en forme, validations et
    formules d'origine (les autres onglets sont retirés)."""
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
    try:
        titres = [_onglet(wb, k).title for k in ONGLETS if _onglet(wb, k) is not None]
    finally:
        wb.close()
    return extraire_onglets(data, titres)
