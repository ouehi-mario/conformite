"""Anomalies du SUIVI TRACA : une catégorie par type d'anomalie, à partir de la table calculée.

Mêmes règles que la colonne OBSERVATION et le CONTRÔLE CODE LIVRAISON du suivi (aucune nouvelle règle)."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from traca.domaine import suivi_traca as stt

SUGGESTION = "CODE REGISTRE SUGGÉRÉ"


@dataclass(frozen=True)
class Categorie:
    feuille: str        # nom de la feuille Excel (31 caractères au plus)
    explication: str
    gravite: str        # "red", "orange" ou "gray" (couleur de l'en-tête)
    lignes: pd.DataFrame


def _colonnes(table: pd.DataFrame) -> list[str]:
    """Colonnes du planteur (sans les blocs de chargement), dans l'ordre du suivi."""
    cols = [c for c in stt.FLAT_BASE if c in table.columns]
    pos = cols.index("CODE PLANTEUR LIVRAISON") + 1 if "CODE PLANTEUR LIVRAISON" in cols else len(cols)
    extra = [c for c in (stt.CONTROLE_COL, SUGGESTION) if c in table.columns]
    return cols[:pos] + extra + cols[pos:]


def categories(table: pd.DataFrame) -> list[Categorie]:
    """Planteurs en anomalie, par catégorie (une même ligne peut figurer dans deux catégories :
    par exemple un code écrit autrement au registre ET en dépassement)."""
    cols = _colonnes(table)
    obs = table["OBSERVATION"].astype(str) if "OBSERVATION" in table else pd.Series("", index=table.index)
    ctrl = table[stt.CONTROLE_COL].astype(str) if stt.CONTROLE_COL in table else pd.Series("", index=table.index)
    signale = ctrl.map(stt.est_signale).astype(bool) & (ctrl != stt.CTRL_ABSENT) & (ctrl != stt.CTRL_SANS_REG)

    def _l(masque, tri=None):
        d = table.loc[masque, cols]
        if tri and tri in d:
            d = d.sort_values(tri, ascending=False, kind="stable")
        return d.reset_index(drop=True)

    seuil = f"{round(stt.SEUIL * 100)} %"
    return [
        Categorie("Hors registre", "Producteurs qui ont livré sans figurer dans le registre (code du registre suggéré "
                  "quand une plantation connue ou un code très proche existe).", "red",
                  _l(obs == stt.OBS_HORS, "LIV TOTAL 2025-2026 (Kg)")),
        Categorie("Dépassement > 100 %", "Planteurs qui ont livré plus que leur estimation (% LIV > 100 %).", "red",
                  _l(obs == stt.OBS_DEP, "% LIV")),
        Categorie(f"Alerte ≥ {seuil}", f"Planteurs qui ont déjà livré au moins {seuil} de leur estimation "
                  "(sans la dépasser).", "orange", _l(obs == stt.OBS_ALERTE, "% LIV")),
        Categorie("Code plantation incohérent", "Livraisons dont le code plantation (Farm_ID) ne correspond pas au "
                  "code planteur.", "red", _l(obs == stt.OBS_INCOH)),
        Categorie("Livré sans estimation", "Planteurs qui ont livré alors que leur estimation est nulle ou absente.",
                  "orange", _l(obs == stt.OBS_SANS_EST, "LIV TOTAL 2025-2026 (Kg)")),
        Categorie("Code livraison à vérifier", "Code planteur de livraison écrit autrement qu'au registre, ou planteur "
                  "retrouvé par son code plantation dans « Per farm ».", "orange", _l(signale)),
        Categorie("Aucune livraison", "Planteurs du registre qui n'ont encore rien livré.", "gray",
                  _l(obs == stt.OBS_AUCUNE)),
    ]