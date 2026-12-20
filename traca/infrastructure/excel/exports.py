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

_COULEURS_ENTETE = {"red": "B71C1C", "orange": "9A5700", "gray": "4B5563"}
_FORMULE = ("=", "+", "-", "@", "\t")


def _sans_formule(v):
    """Neutralise l'injection de formules : « ' » devant un texte qui commence par = + - @ ou une tabulation
    (un « - » seul, valeur vide du suivi, est laissé tel quel)."""
    if isinstance(v, str) and len(v) > 1 and v.startswith(_FORMULE):
        return "'" + v
    return v


def exporter_anomalies(resume: list[tuple], feuilles: list[tuple[str, str, str, pd.DataFrame]],
                       entete: list[str]) -> bytes:
    """Classeur des anomalies : feuille « Résumé » puis une feuille par catégorie (même si elle est vide).
    resume : lignes (catégorie, nombre, poids livré, explication) ; feuilles : (nom, explication, gravité, lignes)."""
    from openpyxl.styles import Alignment, Font, PatternFill

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl", datetime_format="dd/mm/yyyy") as xw:
        pd.DataFrame(resume, columns=["Anomalie", "Planteurs", "Poids livré (kg)", "Explication"]).to_excel(
            xw, sheet_name="Résumé", index=False, startrow=len(entete) + 1)
        ws = xw.sheets["Résumé"]
        for i, texte in enumerate(entete, start=1):
            ws.cell(row=i, column=1, value=_sans_formule(texte)).font = Font(bold=(i == 1), size=13 if i == 1 else 10)
        ligne_titres = len(entete) + 2
        for c in ws[ligne_titres]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1B5E20")
        for r in ws.iter_rows(min_row=ligne_titres + 1):
            r[2].number_format = "#,##0"
            r[3].alignment = Alignment(wrap_text=True, vertical="top")
        for col, largeur in zip("ABCD", (30, 12, 18, 90)):
            ws.column_dimensions[col].width = largeur

        for nom, explication, gravite, df in feuilles:
            d = df.copy()
            for c in d.columns:
                if not pd.api.types.is_numeric_dtype(d[c]) and not pd.api.types.is_datetime64_any_dtype(d[c]):
                    d[c] = d[c].map(_sans_formule)
            d.to_excel(xw, sheet_name=nom, index=False, startrow=2)
            ws = xw.sheets[nom]
            ws.cell(row=1, column=1, value=f"{nom} : {len(d)} planteur(s)").font = Font(bold=True, size=12)
            ws.cell(row=2, column=1, value=explication).font = Font(italic=True, color="4B5563")
            for c in ws[3]:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor=_COULEURS_ENTETE.get(gravite, "4B5563"))
                c.alignment = Alignment(wrap_text=True, vertical="center")
            ws.freeze_panes = "B4"
            if len(d):
                ws.auto_filter.ref = f"A3:{ws.cell(row=3 + len(d), column=len(d.columns)).coordinate}"
            for j, c in enumerate(d.columns, start=1):
                lettre = ws.cell(row=3, column=j).column_letter
                fmt = "0.0%" if c == "% LIV" else ("#,##0.0000" if "(Ha)" in c else
                                                    "#,##0" if any(k in c for k in ("(Kg", "NBRE", "Rendement")) else None)
                if fmt:
                    for cel in ws[lettre][3:]:
                        cel.number_format = fmt
                longueur = max([len(str(c))] + [len(str(v)) for v in d[c].head(300)])
                ws.column_dimensions[lettre].width = min(max(10, longueur + 2), 45)
    return buf.getvalue()
