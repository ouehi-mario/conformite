"""Lecture des colonnes à comparer (fichiers sources ouverts en lecture seule) et export du contrôle
de conformité dans un nouveau classeur."""

from __future__ import annotations

import io
import re
import unicodedata
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from traca.infrastructure.excel.feuilles import FeuilleOrigine, lire_feuilles, noms_onglets


def _norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s).replace("’", "'")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().casefold()


def trouver_onglet(noms: list[str], voulu: str) -> str:
    """Nom exact de l'onglet (espaces, accents et casse ignorés)."""
    for n in noms:
        if _norm(n) == _norm(voulu):
            return n
    raise ValueError(f"Onglet « {voulu} » introuvable (onglets : {', '.join(noms)})")


def trouver_colonne(colonnes, voulu: str, *autres: str) -> str:
    """Nom exact de la colonne dont l'en-tête commence par `voulu` ou par l'un des `autres` noms acceptés
    (espaces, accents, casse ignorés). Les correspondances exactes passent avant les débuts de nom."""
    noms = (voulu, *autres)
    for v in noms:
        for c in colonnes:
            if _norm(c) == _norm(v):
                return c
    for v in noms:
        for c in colonnes:
            if _norm(c).startswith(_norm(v)):
                return c
    cherche = " ou ".join(f"« {v} »" for v in noms)
    raise ValueError(f"Colonne {cherche} introuvable (colonnes : {', '.join(map(str, colonnes))})")


def lire_onglets(source: bytes | str | Path, onglets: dict[str, int | None]) -> dict[str, FeuilleOrigine]:
    """{nom demandé: FeuilleOrigine}. source : octets du fichier ou chemin (le fichier n'est que lu)."""
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    noms = noms_onglets(data)
    exacts = {voulu: trouver_onglet(noms, voulu) for voulu in onglets}
    lues = lire_feuilles(data, list(exacts.values()), {exacts[v]: l for v, l in onglets.items() if l})
    return {voulu: lues[exact] for voulu, exact in exacts.items()}


# --- Export ---------------------------------------------------------------------------------------

_ENTETE = PatternFill("solid", fgColor="1F4E78")
_TYPES = {"Absent du référentiel": "F8CBAD", "Trouvé à un format près (à vérifier)": "FFE699",
          "Doublon": "F4B084", "Champ vide ou suspect": "D9D2E9",
          "Présent seulement dans le référentiel": "DDEBF7"}


def _tableau(ws, df: pd.DataFrame, ligne: int = 1, largeur_max: int = 60) -> None:
    for j, c in enumerate(df.columns, 1):
        cel = ws.cell(ligne, j, str(c))
        cel.font, cel.fill = Font(bold=True, color="FFFFFF"), _ENTETE
        cel.alignment = Alignment(wrap_text=True, vertical="center")
    for i, row in enumerate(df.itertuples(index=False), ligne + 1):
        for j, v in enumerate(row, 1):
            ws.cell(i, j, None if (v is None or (isinstance(v, float) and pd.isna(v))) else v)
    for j, c in enumerate(df.columns, 1):
        long = max([len(str(c))] + [len(str(v)) for v in df.iloc[:, j - 1].head(2000)])
        ws.column_dimensions[get_column_letter(j)].width = min(max(10, long + 2), largeur_max)
    ws.freeze_panes = ws.cell(ligne + 1, 1)
    if len(df):
        ws.auto_filter.ref = f"A{ligne}:{get_column_letter(len(df.columns))}{ligne + len(df)}"


def exporter_conformite(cible: str | Path | None, synthese: pd.DataFrame,
                        onglets: list[tuple[str, str, pd.DataFrame]], sources: pd.DataFrame) -> Path | bytes:
    """synthese : une ligne par vérification. onglets : (nom, phrase d'explication, anomalies).
    cible : chemin du fichier à créer, ou None pour obtenir les octets du classeur."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Synthèse"
    _tableau(ws, synthese, largeur_max=45)
    col_taux = list(synthese.columns).index("Taux de conformité") + 1 if "Taux de conformité" in synthese else None
    if col_taux:
        for i in range(2, len(synthese) + 2):
            ws.cell(i, col_taux).number_format = "0.0%"
    debut = len(synthese) + 4
    ws.cell(debut - 1, 1, "Fichiers et colonnes comparés (lus sans modification)").font = Font(bold=True)
    _tableau(ws, sources, ligne=debut, largeur_max=70)
    ws.freeze_panes = "B2"

    for nom, explication, df in onglets:
        w = wb.create_sheet(nom[:31])
        w.cell(1, 1, explication).font = Font(italic=True)
        if df.empty:
            w.cell(3, 1, "Aucune anomalie.").font = Font(bold=True, color="375623")
            continue
        _tableau(w, df, ligne=3)
        if "Type d'anomalie" in df.columns:
            for i, t in enumerate(df["Type d'anomalie"], 4):
                if t in _TYPES:
                    w.cell(i, 1).fill = PatternFill("solid", fgColor=_TYPES[t])
    return _enregistrer(wb, cible)


def _enregistrer(wb: Workbook, cible: str | Path | None) -> Path | bytes:
    if cible is None:
        tampon = io.BytesIO()
        wb.save(tampon)
        return tampon.getvalue()
    wb.save(Path(cible))
    return Path(cible)


def exporter_tableaux(cible: str | Path | None, onglets: list[tuple[str, str, pd.DataFrame]]) -> Path | bytes:
    """Un onglet par tableau : (nom, phrase d'explication en ligne 1, tableau à partir de la ligne 3)."""
    wb = Workbook()
    wb.remove(wb.active)
    for nom, explication, df in onglets:
        w = wb.create_sheet(nom[:31])
        w.cell(1, 1, explication).font = Font(italic=True)
        if df.empty and len(df.columns) == 0:
            w.cell(3, 1, "Aucune ligne.").font = Font(bold=True, color="375623")
            continue
        _tableau(w, df, ligne=3)
        if "Type d'anomalie" in df.columns:  # même couleur par type que dans le rapport de conformité
            col = list(df.columns).index("Type d'anomalie") + 1
            for i, t in enumerate(df["Type d'anomalie"], 4):
                if t in _TYPES:
                    w.cell(i, col).fill = PatternFill("solid", fgColor=_TYPES[t])
    return _enregistrer(wb, cible)
