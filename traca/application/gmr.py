"""Cas d'usage : charger, contrôler et exporter le registre des membres du groupe RA (GMR).

`charger_gmr` renvoie un objet `RegistreGmr` prêt pour les traitements ultérieurs : les tableaux
utilisent les noms internes de traca.domaine.gmr (« id », « superficie_certifiee »…) ;
`libelles()` donne les noms lisibles pour l'affichage et les exports."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from traca.domaine import gmr as dg
from traca.domaine.registre import prepare_registre
from traca.infrastructure import fichiers
from traca.infrastructure.excel import gmr as xl


@dataclass
class RegistreGmr:
    exploitations: pd.DataFrame      # onglet 1, une ligne par membre
    produits: pd.DataFrame           # onglet 2
    unites: pd.DataFrame             # onglet 3, une ligne par unité agricole (parcelle)
    consolide: pd.DataFrame          # une ligne par exploitation, onglets 1 + 2 + 3 et indicateurs
    anomalies: pd.DataFrame
    completude: pd.DataFrame
    indicateurs: dg.Indicateurs
    infos: dict = field(default_factory=dict)
    # onglets 1, 2, 3 tels quels (en-têtes et valeurs d'origine) : {1: FeuilleOrigine, 2: …, 3: …}
    feuilles_origine: dict = field(default_factory=dict)


def charger_gmr(data: bytes) -> RegistreGmr:
    exp_brut, prod_brut, uni_brut, infos = xl.lire_gmr(data)
    exp = dg.preparer_exploitations(exp_brut)
    prod = dg.preparer_produits(prod_brut)
    uni = dg.preparer_unites(uni_brut)
    consolide = dg.consolider(exp, prod, uni)
    anomalies = dg.controler(exp, prod, uni, consolide)
    return RegistreGmr(exp, prod, uni, consolide, anomalies, dg.completude(exp),
                       dg.indicateurs(consolide, uni, anomalies), infos, xl.lire_feuilles_origine(data))


def registre_pour_controle(data: bytes) -> pd.DataFrame:
    """Registre RA présenté comme le registre OCEAN (une ligne par membre), pour contrôler les livreurs :
    code = identifiant d'exploitation, nom du membre, surface certifiée (sinon totale), genre, village en
    guise de section, nombre d'unités agricoles (onglet 3), estimation de récolte."""
    g = charger_gmr(data).consolide
    surface = pd.to_numeric(g["superficie_certifiee"], errors="coerce").fillna(
        pd.to_numeric(g["superficie_totale"], errors="coerce"))
    return prepare_registre(pd.DataFrame({
        "Code planteur": g["id"], "Producteur": g["membre"], "Aire total (ha)": surface, "Genre": g["genre"],
        "Section": g["village"], "#plantations": g["nb_unites_reel"], "Estimation (Kg)": g["estimation_recolte"]}))


def lire_feuilles_origine(data: bytes) -> dict:
    """Onglets 1, 2 et 3 tels quels, sans nettoyage ni contrôle : {1: FeuilleOrigine, 2: …, 3: …}.
    Lève ValueError si ce n'est pas un registre GMR."""
    xl.lire_gmr(data)  # vérifie la présence des 3 onglets (message d'erreur clair)
    return xl.lire_feuilles_origine(data)


def extraire_feuilles(data: bytes) -> bytes:
    """Classeur ne contenant que les onglets 1, 2 et 3, sans aucune modification."""
    return xl.extraire_feuilles(data)


def est_un_gmr(data: bytes) -> bool:
    try:
        return xl.est_un_gmr(data)
    except Exception:  # noqa: BLE001 - fichier illisible : ce n'est pas un GMR
        return False


def fichiers_du_poste() -> list[Path]:
    return fichiers.fichiers_gmr()


def synthese(registre: RegistreGmr, par: str) -> pd.DataFrame:
    return dg.synthese(registre.consolide, par)


def libelles(df: pd.DataFrame) -> pd.DataFrame:
    """Mêmes données, colonnes renommées en libellés lisibles."""
    return df.rename(columns=dg.LIBELLES)


COLONNES_CONSOLIDE = ["id", "membre", "genre", "annee_naissance", "village", "district", "region_inspection",
                      "telephone", "id_national", "superficie_totale", "superficie_certifiee", "nb_unites",
                      "nb_unites_reel", "superficie_unites", "produit", "estimation_recolte", "recolte_precedente",
                      "vendu_precedent", "rendement_estime", "rendement_precedent", "evolution_recolte",
                      "part_vendue", "latitude", "longitude", "inspecteur", "date_inspection",
                      "travailleurs_permanents", "travailleurs_temporaires", "ligne_excel"]


def exporter(registre: RegistreGmr) -> bytes:
    """Classeur de travail : consolidé, anomalies, complétude, unités, synthèses."""
    return xl.exporter_gmr({
        "Exploitations": libelles(registre.consolide[COLONNES_CONSOLIDE]),
        "Unités agricoles": libelles(registre.unites),
        "Anomalies": registre.anomalies,
        "Complétude": registre.completude,
        "Par village": synthese(registre, "village"),
        "Par inspecteur": synthese(registre, "inspecteur"),
    })
