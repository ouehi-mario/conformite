"""Cas d'usage : suivi des livraisons (calcul + export Excel) et contrôles par rapport au registre."""

from __future__ import annotations

import pandas as pd

from traca.domaine.controle_registre import (HORS_REGISTRE, hors_registre_par_lot, lignes_du_producteur,
                                            lignes_hors_registre, planteurs_sans_livraison,
                                            verifier_registre)
from traca.domaine.livraisons import lignes_avec_controles
from traca.domaine.registre import registre_avec_controles
from traca.domaine.suivi import BASE_MAX, compute
from traca.infrastructure.excel import exports
from traca.infrastructure.excel.export_suivi import to_excel


def calculer_suivi(reg: pd.DataFrame, liv: pd.DataFrame, base: str = BASE_MAX, seuil: float = 0.70,
                   dedupe: bool = False) -> tuple[dict[str, pd.DataFrame], bytes]:
    """Résultat du suivi (planteurs, lots, sections, anomalies, indicateurs) et son export Excel."""
    res = compute(reg, liv, base, seuil, dedupe)
    return res, to_excel(res)


def controler_livreurs(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par producteur ayant livré : est-il au registre ? (+ code suggéré)."""
    return verifier_registre(reg, liv)


def hors_registre_lot_par_lot(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Poids et producteurs livrés hors registre, lot par lot."""
    return hors_registre_par_lot(reg, liv)


def livraisons_du_producteur(liv: pd.DataFrame, farmer_id: str) -> pd.DataFrame:
    """Lignes de livraison d'un producteur du contrôle registre."""
    return lignes_du_producteur(liv, farmer_id)


def sans_livraison(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Planteurs du registre qui n'ont pas livré."""
    return planteurs_sans_livraison(reg, liv)


exporter_sans_livraison = exports.exporter_sans_livraison


def exporter_hors_registre(reg: pd.DataFrame, liv: pd.DataFrame, source: str = "") -> bytes:
    """Excel des producteurs ayant livré sans être au registre, avec le détail de leurs livraisons."""
    controle = verifier_registre(reg, liv)
    hors = controle[controle["Au registre"] == HORS_REGISTRE].reset_index(drop=True)
    lignes = lignes_hors_registre(reg, liv)
    poids_total = float(liv["poids"].sum())
    resume = [
        ("Source", source),
        ("Période", f"{liv['date'].min():%d/%m/%Y} → {liv['date'].max():%d/%m/%Y}"
         if liv["date"].notna().any() else ""),
        ("Lots d'export contrôlés", int(liv["lot"].nunique())),
        ("Producteurs ayant livré", len(controle)),
        ("Producteurs hors registre", len(hors)),
        ("Lignes de livraison hors registre", len(lignes)),
        ("Poids livré hors registre (kg)", float(hors["Poids livré (kg)"].sum())),
        ("Part du poids livré", f"{hors['Poids livré (kg)'].sum() / poids_total:.1%}" if poids_total else ""),
    ]
    return exports.exporter_hors_registre(hors, lignes, resume)


def livraisons_controlees(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Lignes de livraison (colonnes de la feuille Livraison) avec les contrôles ligne par ligne."""
    return lignes_avec_controles(reg, liv)


def registre_controle(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Registre (colonnes de la feuille Registre) avec contrôles de saisie et poids livré."""
    return registre_avec_controles(reg, liv)


exporter_registre = exports.exporter_registre
exporter_livraisons = exports.exporter_livraisons
exporter_controle_registre = exports.exporter_controle_registre
