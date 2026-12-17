"""Calculs mis en cache, partagés par plusieurs pages (et par la synthèse de l'accueil).

Une même fonction en cache donne le même résultat sur toutes les pages : la page d'accueil réutilise ainsi,
sans le refaire, le contrôle de conformité ou le suivi déjà calculés sur leur page."""

from __future__ import annotations

from io import BytesIO

import pandas as pd
import streamlit as st
from openpyxl import load_workbook

from traca.application import conformite as cas_conf, suivi as cas_suivi, suivi_traca as cas_traca
from traca.domaine import suivi_traca as stt


@st.cache_data(show_spinner="Comparaison des codes…", max_entries=5)
def conformite(fichiers: tuple, verifications: tuple) -> cas_conf.Resultat:
    """fichiers : ((source, nom, octets), …)."""
    return cas_conf.controler({s: d for s, _, d in fichiers}, {s: n for s, n, _ in fichiers}, list(verifications))


@st.cache_data(show_spinner=False, max_entries=10)
def controle_livreurs(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    return cas_suivi.controler_livreurs(reg, liv)


@st.cache_data(show_spinner="Calcul du livré par planteur…", max_entries=5)
def livre_vs_estimation(reg: pd.DataFrame, liv: pd.DataFrame) -> dict:
    """% livré global (livré / estimation) et nombre de planteurs au-delà du seuil d'alerte (70 %)."""
    table = cas_traca.construire(reg, liv, (), (), False)["table"]
    tot = stt.totals(table)
    taux = pd.to_numeric(table["% LIV"], errors="coerce")
    return {"taux": tot["% LIV"], "alerte": int((taux >= stt.SEUIL).sum()), "depasse": int((taux > 1).sum()),
            "livre": tot["LIV TOTAL 2025-2026 (Kg)"], "estimation": tot["Estimation (Kg)"]}


@st.cache_data(show_spinner=False, max_entries=20)
def nb_lignes(data: bytes) -> int:
    """Lignes de données (sans l'en-tête) de la plus grande feuille du classeur."""
    wb = load_workbook(BytesIO(data), read_only=True)
    try:
        return max(((ws.max_row or 0) - 1 for ws in wb.worksheets), default=0)
    finally:
        wb.close()
