"""Éléments d'interface communs : chaque page les utilise pour que toutes se présentent de la même façon.

Règles de présentation de l'application :
  - en haut de page, une phrase d'introduction (intro) ;
  - une rangée d'indicateurs encadrés ; un indicateur d'anomalie (indicateur_alerte) est vert à 0,
    orange (ou rouge) au-delà, avec un mot qui dit pourquoi ;
  - chaque bloc de contenu est une carte blanche avec un titre et un sous-titre (carte) ;
  - les filtres sont alignés sur une ligne, terminée par « Réinitialiser » (bouton_reinitialiser) ;
  - un seul bouton principal (rose) par page : le livrable ; les autres exports sont secondaires ;
  - unités en minuscules : kg, t, ha ;
  - couleurs (habillage.py) : rose pour les boutons uniquement ; ✓ vert = conforme, ⚠ orange = à vérifier,
    ✕ rouge = anomalie, ℹ bleu = information ; une couleur de statut est toujours accompagnée de son icône.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import streamlit as st

from traca.presentation.streamlit import habillage as hb
from traca.presentation.streamlit.format import fmt

# Couleurs de statut : définies une seule fois dans habillage.py (reprises par .streamlit/config.toml).
# Le rose de la marque est réservé aux boutons.
VERT, ORANGE, ROUGE = hb.CONFORME.couleur, hb.A_VERIFIER.couleur, hb.ANOMALIE.couleur

# Seuils du taux de conformité (réglables ici) : vert à partir de SEUIL_CONFORME, orange à partir de
# SEUIL_A_VERIFIER, rouge en dessous.
SEUIL_CONFORME = 0.99
SEUIL_A_VERIFIER = 0.95


def statut_taux(taux: float, conforme: float = SEUIL_CONFORME, a_verifier: float = SEUIL_A_VERIFIER) -> hb.Statut:
    """Statut d'un taux de conformité : conforme (vert), à vérifier (orange) ou anomalie (rouge)."""
    return hb.CONFORME if taux >= conforme else (hb.A_VERIFIER if taux >= a_verifier else hb.ANOMALIE)


def couleur_taux(taux: float) -> str:
    """Nom Streamlit de la couleur du statut d'un taux (delta_color, badge…)."""
    return statut_taux(taux).nom


def etiquette(couleur: str, texte: str) -> str:
    """Texte d'un statut précédé de son icône (✓ vert, ⚠ orange, ✕ rouge, ℹ bleu) : la couleur n'est
    jamais le seul repère."""
    icone = hb.STATUTS[couleur].icone if couleur in hb.STATUTS else ""
    return f"{icone} {texte}" if icone else texte


def intro(texte: str) -> None:
    """Phrase d'introduction sous le titre de la page : ce que fait la page."""
    st.caption(texte)


def indicateur_alerte(libelle: str, n: int, *, valeur: str | None = None, ok: str = "aucun",
                      ko: str = "à vérifier", grave: bool = False, help: str | None = None) -> None:
    """Indicateur d'anomalie : ✓ vert si n = 0, ⚠ orange (✕ rouge si grave) sinon."""
    couleur = ("red" if grave else "orange") if n else "green"
    st.metric(libelle, valeur if valeur is not None else fmt(n), border=True,
              delta=etiquette(couleur, ko if n else ok), delta_color=couleur,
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
