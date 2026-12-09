"""Cas d'usage : registre Fairtrade (onglets « Producteurs » et « Plantations »), restitué sans
modification pour les traitements ultérieurs."""

from __future__ import annotations

from pathlib import Path

from traca.infrastructure import fichiers
from traca.infrastructure.excel import fairtrade as xl


def lire_feuilles_origine(data: bytes) -> dict:
    """{titre: FeuilleOrigine} pour « Producteurs » et « Plantations », valeurs d'origine.
    Lève ValueError si ce n'est pas un registre Fairtrade."""
    return xl.lire_feuilles_origine(data)


def extraire_feuilles(data: bytes) -> bytes:
    """Classeur ne contenant que « Producteurs » et « Plantations », sans aucune modification."""
    return xl.extraire_feuilles(data)


def fichiers_du_poste() -> list[Path]:
    return fichiers.fichiers_fairtrade()
