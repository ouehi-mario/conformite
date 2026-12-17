"""Producteurs du registre OCEAN sans parcelle : planteurs de « Per farmer » qui n'ont aucune ligne dans
« Per farm » du même registre, et copie du registre sans ces planteurs.

Les codes sont comparés espaces de début/fin et casse ignorés (clé exacte). Un planteur dont le code n'est
retrouvé dans « Per farm » qu'à un format près (CL-0001 / CL_0001…) est signalé « à vérifier » et n'est pas
coché par défaut. Le fichier chargé n'est jamais modifié : le résultat est une copie."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from traca.application.conformite import OC_PLANTATIONS_PARENT, OC_PLANTEURS
from traca.domaine.conformite import cle_exacte, cle_format
from traca.domaine.entetes import synonymes
from traca.infrastructure.excel.conformite import lire_onglets, trouver_colonne
from traca.infrastructure.excel.suppression_lignes import supprimer_lignes

SANS_PARCELLE = "Aucune parcelle dans « Per farm »"
A_VERIFIER = "Parcelle(s) dans « Per farm » sous un autre format de code : à vérifier"


@dataclass
class Analyse:
    planteurs: pd.DataFrame       # planteurs sans parcelle : « Ligne OCEAN », « Motif », colonnes d'origine
    orphelines: pd.DataFrame      # parcelles dont le planteur n'est pas dans « Per farmer » (information)
    onglet_planteurs: str         # titre exact de l'onglet « Per farmer »
    col_code: str                 # colonne du code planteur dans « Per farmer »
    nb_planteurs: int             # planteurs lus dans « Per farmer » (code non vide)
    nb_parcelles: int             # parcelles lues dans « Per farm »


def analyser(source: bytes | str | Path) -> Analyse:
    """Planteurs de « Per farmer » sans aucune parcelle dans « Per farm » (le fichier n'est que lu)."""
    f = lire_onglets(source, {OC_PLANTEURS.onglet: OC_PLANTEURS.ligne_entete,
                              OC_PLANTATIONS_PARENT.onglet: OC_PLANTATIONS_PARENT.ligne_entete})
    pf, pa = f[OC_PLANTEURS.onglet], f[OC_PLANTATIONS_PARENT.onglet]
    col = trouver_colonne(pf.tableau.columns, *synonymes(OC_PLANTEURS.colonne))
    col_pa = trouver_colonne(pa.tableau.columns, *synonymes(OC_PLANTATIONS_PARENT.colonne))

    parents = pa.tableau[col_pa]
    exacts, formats = set(parents.map(cle_exacte)) - {""}, set(parents.map(cle_format)) - {""}
    cles = pf.tableau[col].map(cle_exacte)
    sans = pf.tableau[(cles != "") & ~cles.isin(exacts)].copy()
    sans.insert(0, "Motif", [A_VERIFIER if cle_format(v) in formats else SANS_PARCELLE for v in sans[col]])
    sans.index.name = "Ligne OCEAN"

    connus = set(cles) - {""}
    orph = pa.tableau[(parents.map(cle_exacte) != "") & ~parents.map(cle_exacte).isin(connus)].copy()
    orph.index.name = "Ligne OCEAN"
    return Analyse(sans.reset_index(), orph.reset_index(), pf.titre, col,
                   int((cles != "").sum()), len(pa.tableau))


def registre_sans_planteurs(source: bytes | str | Path, analyse: Analyse, lignes: set[int]) -> bytes:
    """Copie du registre sans les lignes `lignes` (numéros Excel) de « Per farmer ». Seul cet onglet est
    réécrit ; le reste du classeur est recopié tel quel. Refuse une ligne qui a une parcelle."""
    permises = set(analyse.planteurs["Ligne OCEAN"])
    hors = set(lignes) - permises
    if hors:
        raise ValueError("Ligne(s) refusée(s), le planteur a des parcelles : " + ", ".join(map(str, sorted(hors))))
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    return supprimer_lignes(data, {analyse.onglet_planteurs: set(lignes)})
