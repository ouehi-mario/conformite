"""Registre Fairtrade (classeur à deux onglets « Producteurs » et « Plantations »)."""

from __future__ import annotations

import unicodedata

from traca.infrastructure.excel.feuilles import FeuilleOrigine, extraire_onglets, lire_feuilles, noms_onglets

ONGLETS = ("Producteurs", "Plantations")


def _norm(texte: str) -> str:
    t = unicodedata.normalize("NFKD", str(texte))
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).lower().split())


def titres_onglets(data: bytes) -> list[str]:
    """Noms exacts des onglets « Producteurs » et « Plantations » (sans tenir compte des majuscules,
    accents ni espaces autour). Lève ValueError s'il en manque un."""
    presents = noms_onglets(data)
    trouves = [next((n for n in presents if _norm(n) == _norm(o)), None) for o in ONGLETS]
    manquants = [o for o, t in zip(ONGLETS, trouves) if t is None]
    if manquants:
        raise ValueError("Ce classeur n'est pas un registre Fairtrade : onglet(s) "
                         + ", ".join(f"« {m} »" for m in manquants) + " introuvable(s). Onglets présents : "
                         + ", ".join(f"« {n} »" for n in presents))
    return trouves


def lire_feuilles_origine(data: bytes) -> dict[str, FeuilleOrigine]:
    """Onglets « Producteurs » et « Plantations » sans modification (en-tête détecté : ligne 3 pour
    Producteurs, sous la ligne « * » et la ligne des numéros de colonnes ; ligne 1 pour Plantations)."""
    return lire_feuilles(data, titres_onglets(data))


def extraire_feuilles(data: bytes) -> bytes:
    return extraire_onglets(data, titres_onglets(data))
