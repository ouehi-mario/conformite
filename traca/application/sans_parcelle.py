"""Cohérence interne du registre OCEAN : planteurs de « Per farmer » qui n'ont aucune ligne dans « Per farm »
(producteurs sans parcelle), parcelles de « Per farm » dont le planteur n'est pas dans « Per farmer »
(parcelles sans producteur), et copie du registre sans ceux qu'on choisit de retirer.

Les codes sont comparés espaces de début/fin et casse ignorés (clé exacte). Un code retrouvé de l'autre
côté seulement à un format près (CL-0001 / CL_0001…) est signalé « à vérifier » et n'est pas coché par défaut.
Le fichier chargé n'est jamais modifié : le résultat est une copie."""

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
SANS_PRODUCTEUR = "Planteur absent de « Per farmer »"
A_VERIFIER_PARCELLE = "Planteur dans « Per farmer » sous un autre format de code : à vérifier"


@dataclass
class Analyse:
    planteurs: pd.DataFrame       # planteurs sans parcelle : « Ligne OCEAN », « Motif », colonnes d'origine
    orphelines: pd.DataFrame      # parcelles sans producteur : « Ligne OCEAN », « Motif », colonnes d'origine
    onglet_planteurs: str         # titre exact de l'onglet « Per farmer »
    onglet_parcelles: str         # titre exact de l'onglet « Per farm »
    col_code: str                 # colonne du code planteur dans « Per farmer »
    nb_planteurs: int             # planteurs lus dans « Per farmer » (code non vide)
    nb_parcelles: int             # parcelles lues dans « Per farm »


def analyser(source: bytes | str | Path) -> Analyse:
    """Producteurs sans parcelle et parcelles sans producteur (le fichier n'est que lu)."""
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

    connus, connus_format = set(cles) - {""}, set(pf.tableau[col].map(cle_format)) - {""}
    cles_pa = parents.map(cle_exacte)
    orph = pa.tableau[(cles_pa != "") & ~cles_pa.isin(connus)].copy()
    orph.insert(0, "Motif", [A_VERIFIER_PARCELLE if cle_format(v) in connus_format else SANS_PRODUCTEUR
                             for v in orph[col_pa]])
    orph.index.name = "Ligne OCEAN"
    return Analyse(sans.reset_index(), orph.reset_index(), pf.titre, pa.titre, col,
                   int((cles != "").sum()), len(pa.tableau))


def registre_nettoye(source: bytes | str | Path, analyse: Analyse, planteurs: set[int] = frozenset(),
                     parcelles: set[int] = frozenset()) -> bytes:
    """Copie du registre sans les lignes `planteurs` de « Per farmer » et `parcelles` de « Per farm »
    (numéros Excel). Seuls ces onglets sont réécrits ; le reste du classeur est recopié tel quel. Refuse une
    ligne qui n'est pas dans l'analyse (planteur qui a des parcelles, parcelle dont le planteur existe)."""
    for lignes, permises, quoi in ((planteurs, analyse.planteurs, "le planteur a des parcelles"),
                                   (parcelles, analyse.orphelines, "le planteur de la parcelle existe")):
        hors = set(lignes) - set(permises["Ligne OCEAN"])
        if hors:
            raise ValueError(f"Ligne(s) refusée(s), {quoi} : " + ", ".join(map(str, sorted(hors))))
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    return supprimer_lignes(data, {analyse.onglet_planteurs: set(planteurs),
                                   analyse.onglet_parcelles: set(parcelles)})
