"""Cas d'usage : feuille « SUIVI TRACA 25-26 » (construction, saisies manuelles, export Excel)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

from traca.domaine import anomalies_suivi, rapport_suivi
from traca.domaine import suivi_traca as stt
from traca.infrastructure import fichiers, saisies_json
from traca.infrastructure.excel import exports
from traca.infrastructure.excel import suivi_traca as excel_traca
from traca.infrastructure.fichiers import FICHIER_SAISIES
from traca.infrastructure.pdf import rapport_suivi as pdf_rapport

LOGO = Path(__file__).resolve().parents[2] / "static" / "logo_ocean.png"


def lire_mise_en_page(data: bytes | None) -> tuple[tuple, tuple, dict, str]:
    """Ordre des lots, notes, saisies et titre d'une feuille SUIVI TRACA existante dans le classeur."""
    lay = excel_traca.read_layout(data) if data else None
    if lay is None:
        return (), (), {}, stt.TITRE
    return tuple(lay.lots), tuple(lay.notes.items()), lay.saisies, lay.titre


def construire(reg: pd.DataFrame, liv: pd.DataFrame, lots: tuple, notes: tuple, ajouter: bool) -> dict:
    lay = stt.Layout(lots=list(lots), notes=dict(notes))
    return stt.build(reg, liv, lay, ajouter_manquants=ajouter)


def saisies_sur_disque() -> bool:
    """Vrai sur le poste : les saisies (NBRE SACS, N° BA) sont gardées dans FICHIER_SAISIES. Faux sur Streamlit
    Cloud : le serveur est partagé par tous les utilisateurs et son disque est effacé au redémarrage ; les
    saisies restent alors dans la session de chacun (à conserver en exportant la feuille SUIVI TRACA)."""
    return fichiers.poste_local()


def charger_saisies() -> dict[tuple[str, str], dict]:
    return saisies_json.charger_saisies(FICHIER_SAISIES) if saisies_sur_disque() else {}


def enregistrer_saisies(saisies: dict[tuple[str, str], dict]) -> None:
    if saisies_sur_disque():
        saisies_json.enregistrer_saisies(FICHIER_SAISIES, saisies)


def saisies_de_feuille(data: bytes) -> dict[tuple[str, str], dict] | None:
    """Saisies (NBRE SACS, N° BA) d'une feuille SUIVI TRACA exportée ; None si le classeur n'en a pas."""
    lay = excel_traca.read_layout(data)
    return None if lay is None else lay.saisies


def exporter(table: pd.DataFrame, lots: list[str], ind: dict, titre: str = stt.TITRE) -> bytes:
    return excel_traca.to_excel(table, lots, ind, titre)


def rapport_pdf(table: pd.DataFrame, lots: list[str], reg: pd.DataFrame, liv: pd.DataFrame, titre: str,
                sources: list[tuple[str, str]], suggestions: dict | None = None) -> bytes:
    """Rapport PDF : producteurs en alerte (>= 70 %), en dépassement (> 100 %) et hors registre, lot par lot."""
    rap = rapport_suivi.construire(table, lots, reg, liv, titre, suggestions)
    return pdf_rapport.rendre(rap, sources, dt.datetime.now(), logo=LOGO)


def anomalies_excel(table: pd.DataFrame, source: str = "") -> bytes:
    """Classeur des anomalies du suivi : Résumé, puis Hors registre, Dépassement > 100 %, Alerte ≥ 70 %,
    Code plantation incohérent, Livré sans estimation, Code livraison à vérifier, Aucune livraison."""
    cats = anomalies_suivi.categories(table)
    poids = "LIV TOTAL 2025-2026 (Kg)"
    resume = [(c.feuille, len(c.lignes), float(c.lignes[poids].sum()) if poids in c.lignes else 0.0, c.explication)
              for c in cats]
    entete = ["Anomalies du SUIVI TRACA", f"Généré le {dt.datetime.now():%d/%m/%Y à %H:%M}"]
    if source:
        entete.append(f"Données : {source}")
    return exports.exporter_anomalies(resume, [(c.feuille, c.explication, c.gravite, c.lignes) for c in cats], entete)
