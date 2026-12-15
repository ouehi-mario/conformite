"""Éléments d'interface communs : chaque page les utilise pour que toutes se présentent de la même façon.

Règles de présentation de l'application :
  - en haut de page, une phrase d'introduction (intro) ;
  - une rangée d'indicateurs encadrés ; un indicateur d'anomalie (indicateur_alerte) est vert à 0,
    orange (ou rouge) au-delà, avec un mot qui dit pourquoi ;
  - chaque bloc de contenu est une carte blanche avec un titre et un sous-titre (carte) ;
  - les filtres sont alignés sur une ligne, terminée par « Réinitialiser » (bouton_reinitialiser) ;
  - un seul bouton principal (rose) par page : le livrable ; les autres exports sont secondaires ;
  - unités en minuscules : kg, t, ha ;
  - couleurs : rose pour les boutons et commandes ; vert, orange, rouge pour les statuts.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import streamlit as st

from traca.presentation.streamlit import habillage as hb
from traca.presentation.streamlit.format import fmt

# Couleurs de statut (identiques à greenColor / orangeColor / redColor de .streamlit/config.toml).
# Le rose de la marque (primaryColor) est réservé aux boutons et aux commandes.
VERT, ORANGE, ROUGE = "#2FA866", "#F08C2E", "#E5484D"


def couleur_taux(taux_min: float) -> str:
    """Statut d'un taux de conformité : vert à 100 %, orange à partir de 99 %, rouge en dessous."""
    return "green" if taux_min >= 1 else ("orange" if taux_min >= 0.99 else "red")


def intro(texte: str) -> None:
    """Phrase d'introduction sous le titre de la page : ce que fait la page."""
    st.caption(texte)


def indicateur_alerte(libelle: str, n: int, *, valeur: str | None = None, ok: str = "aucun",
                      ko: str = "à vérifier", grave: bool = False, help: str | None = None) -> None:
    """Indicateur d'anomalie : vert si n = 0, orange (rouge si grave) sinon."""
    st.metric(libelle, valeur if valeur is not None else fmt(n), border=True,
              delta=ko if n else ok, delta_color=("red" if grave else "orange") if n else "green",
              delta_arrow="off", help=help)


@contextmanager
def carte(cle: str, titre: str, sous_titre: str = "") -> Iterator[None]:
    """Bloc de contenu : carte blanche (style dans habillage.CSS) avec titre et sous-titre."""
    with st.container(key=f"carte-{cle}"):
        hb.entete_carte(titre, sous_titre)
        yield


def bouton_reinitialiser(cles: list[str], key: str) -> None:
    """Remet les filtres à leur valeur par défaut : leurs clés sont retirées de la session, et chaque widget
    repart de sa valeur par défaut au rerun suivant."""
    def _remettre() -> None:
        for cle in cles:
            st.session_state.pop(cle, None)
    st.button("Réinitialiser", icon=":material/filter_alt_off:", on_click=_remettre, key=key,
              help="Remet tous les filtres à zéro.")
