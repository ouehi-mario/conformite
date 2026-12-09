"""Normalisation des textes et des codes (planteur, plantation, sections…).

Règles pures : aucune lecture de fichier, aucun affichage."""

from __future__ import annotations

import re
import unicodedata

import pandas as pd


def _norm_header(text) -> str:
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.lower().split())


def _texte(value) -> str:
    """Valeur d'origine en texte (sans espaces autour), « » si vide."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    return str(value).strip()


def clean_code(value) -> str:
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    return str(value).strip().upper()


def normalize_label(value) -> str:
    """Harmonise une saisie libre : majuscules, sans accents ni ponctuation,
    espace entre lettres et chiffres (WALOU1 -> WALOU 1)."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    s = unicodedata.normalize("NFKD", str(value))
    s = "".join(c for c in s if not unicodedata.combining(c)).upper()
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    s = re.sub(r"(?<=[A-Z])(?=\d)|(?<=\d)(?=[A-Z])", " ", s)
    return " ".join(s.split())


def cle_code(value) -> str:
    """Clé de rapprochement : sans espaces, tirets ni zéros de tête des nombres.
    « YEYAFT 0451 », « yeyaft-451 » et « YEYAFT451 » donnent la même clé YEYAFT451."""
    s = re.sub(r"[^A-Z0-9]", "", clean_code(value))
    return re.sub(r"(?<![0-9])0+(?=[0-9])", "", s)


def _code_planteur_de_plantation(farm_id: str) -> str:
    """SOCA-0928-P1 -> SOCA-0928 ; YEYAFT4518 P1-P1 -> YEYAFT4518."""
    """… et ECA0008-1 -> ECA0008 (suffixe -1 / -12 ; un suffixe à 3 chiffres et plus est un numéro)."""
    f = str(farm_id or "").strip().upper()
    if not f:
        return ""
    base = re.sub(r"-P\d+$", "", f)
    if base == f:
        base = re.sub(r"-\d{1,2}$", "", f)
    return base.split(" ")[0]
