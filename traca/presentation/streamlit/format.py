"""Mise en forme des nombres pour l'affichage, au format français :
espace insécable pour les milliers, virgule décimale (« 3 842 kg », « 71,4 % »)."""

import os
from datetime import date

import pandas as pd

ESPACE = "\u00a0"  # espace insécable : « 3 842 » ne se coupe pas en fin de ligne


def fmt(n, dec=0):
    if n is None or pd.isna(n):
        return "-"
    return f"{n:,.{dec}f}".replace(",", ESPACE).replace(".", ",")


def pct(x, dec=1):
    """Taux (0,714) -> « 71,4 % »."""
    if x is None or pd.isna(x):
        return "-"
    return f"{fmt(x * 100, dec)}{ESPACE}%"


JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


def date_du_jour(d: date) -> str:
    """« Mercredi 16 décembre 2026 » (sans dépendre de la langue du système)."""
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]} {d.year}"


def campagne(d: date) -> str:
    """Campagne cacao en cours (elle commence en octobre) ; TRACA_CAMPAGNE la remplace, ex. « 2026-2027 »."""
    if os.environ.get("TRACA_CAMPAGNE"):
        return os.environ["TRACA_CAMPAGNE"]
    debut = d.year if d.month >= 10 else d.year - 1
    return f"{debut}-{debut + 1}"
