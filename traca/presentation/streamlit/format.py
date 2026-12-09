"""Mise en forme des nombres pour l'affichage (espace comme séparateur de milliers)."""

import pandas as pd


def fmt(n, dec=0):
    if n is None or pd.isna(n):
        return "-"
    return f"{n:,.{dec}f}".replace(",", " ")
