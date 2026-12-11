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


def _vide(value) -> bool:
    return value is None or (not isinstance(value, str) and pd.isna(value))


def _en_texte(value) -> str:
    """Texte d'une cellule ; un nombre entier lu comme réel (colonne avec des cases vides) garde
    son écriture d'origine : 123.0 → « 123 »."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _texte(value) -> str:
    """Valeur d'origine en texte (sans espaces autour), « » si vide."""
    return "" if _vide(value) else _en_texte(value).strip()


def clean_code(value) -> str:
    return "" if _vide(value) else _en_texte(value).strip().upper()


def normalize_label(value) -> str:
    """Harmonise une saisie libre : majuscules, sans accents ni ponctuation,
    espace entre lettres et chiffres (WALOU1 -> WALOU 1)."""
    if _vide(value):
        return ""
    s = unicodedata.normalize("NFKD", _en_texte(value))
    s = "".join(c for c in s if not unicodedata.combining(c)).upper()
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    s = re.sub(r"(?<=[A-Z])(?=\d)|(?<=\d)(?=[A-Z])", " ", s)
    return " ".join(s.split())


def cle_code(value) -> str:
    """Clé de rapprochement : blocs de lettres et de nombres (zéros de tête retirés, accents ignorés),
    dans l'ordre. « YEYAFT 0451 », « yeyaft-451 » et « YEYAFT451 » donnent la même clé YEYAFT|451.
    Les séparateurs restent des frontières : « ECA0008-1 » (ECA|8|1) n'est pas ECA0081 (ECA|81)."""
    s = "".join(c for c in unicodedata.normalize("NFKD", clean_code(value)) if not unicodedata.combining(c))
    return "|".join(str(int(b)) if b.isdigit() else b for b in re.findall(r"[A-Z]+|\d+", s))


def _code_planteur_de_plantation(farm_id: str) -> str:
    """Code planteur contenu dans un code plantation : SOCA-0928-P1 -> SOCA-0928 ;
    YEYAFT4518 P1-P1 -> YEYAFT4518 ; YEYAFT 0451-P1 -> YEYAFT 0451 ; ECA0008-1 -> ECA0008
    (suffixe -1 / -12 ; un suffixe à 3 chiffres et plus est un numéro)."""
    f = clean_code(farm_id)
    if not f:
        return ""
    base = f
    while True:  # suffixes « -P1 », « P1 », « -P1-P1 »…
        b = re.sub(r"(?:[\s-]+|(?<=\d))P\d+$", "", base).strip()
        if b == base or not b:
            break
        base = b
    if base == f:
        base = re.sub(r"-\d{1,2}$", "", f)
    return base.strip()


def plantation_incoherente(farm_id, farmer_id) -> bool:
    """Vrai si un code plantation est renseigné mais n'appartient pas au planteur (SOCA-0928-P1 est
    bien à SOCA-0928 ; « YEYAFT 0451-P1 » à YEYAFT0451, à un format près). Plantation vide : False."""
    f = clean_code(farm_id)
    if not f:
        return False
    p = clean_code(farmer_id)
    return not (f.startswith(p + "-") or f.startswith(p + " ")
                or cle_code(_code_planteur_de_plantation(f)) == cle_code(p))
