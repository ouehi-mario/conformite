"""En-têtes équivalents du registre OCEAN : les registres existent en français (« Code Plantation »,
« Aire (Ha) »…) et en anglais (« Farm Code », « Area (Ha) »…). Une colonne écrite dans l'une ou l'autre
langue est la même colonne : présente, elle n'est pas ajoutée ; cherchée, elle est trouvée."""

from __future__ import annotations

import re
import unicodedata

# Chaque groupe : le nom de la référence (REFERENCE_REGISTRE_OCEAN) d'abord, puis ses équivalents.
EQUIVALENTS: tuple[tuple[str, ...], ...] = (
    ("Code Producteur", "Farmer Code"),
    ("Code Plantation", "Farm Code"),
    ("Nom Producteur", "Farmer Name"),
    ("Aire (Ha)", "Area (Ha)"),
    ("Genre", "Gender"),
    ("Rendement moyen (kg/ha)", "Average Yield (kg/ha)"),
    ("Estimation moyenne (kg)", "Average Estimation (kg)", "Estimation (kg)"),
    ("#plantations", "#farms"),
    ("Nom entrepôt", "Warehouse Name"),
    ("Pays", "Country"),
)


def norm(texte) -> str:
    """En-tête normalisé : minuscules, sans accents, espaces simples (espaces de début et de fin retirés)."""
    t = unicodedata.normalize("NFKD", str(texte or "").replace("’", "'")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).strip().casefold()


_CANON = {norm(n): norm(g[0]) for g in EQUIVALENTS for n in g}
_GROUPE = {norm(n): g for g in EQUIVALENTS for n in g}


def canon(texte) -> str:
    """Clé commune aux en-têtes équivalents (celle du nom de la référence) ; sinon l'en-tête normalisé."""
    n = norm(texte)
    return _CANON.get(n, n)


def synonymes(nom: str) -> tuple[str, ...]:
    """Le nom puis ses équivalents dans l'autre langue (le nom seul s'il n'en a pas)."""
    g = _GROUPE.get(norm(nom))
    return (nom,) + tuple(x for x in g if norm(x) != norm(nom)) if g else (nom,)
