"""Garde les fichiers chargés quand on actualise la page du navigateur (F5).

Streamlit perd st.session_state à chaque actualisation : il faudrait recharger tous les fichiers. Ici, les
fichiers chargés et les choix faits (feuille, registre utilisé, saisies…) sont gardés dans la mémoire du
serveur de l'application, sous un identifiant de session écrit dans l'adresse de la page (« ?session=… »).
Après une actualisation, la même adresse retrouve les mêmes fichiers. Rien n'est écrit sur disque ni envoyé
ailleurs ; la mémoire est libérée au bout de DUREE, ou à l'arrêt de l'application.
"""

from __future__ import annotations

import time
import uuid

import streamlit as st

PARAM = "session"
DUREE = 12 * 3600          # secondes : une session non utilisée est oubliée au bout de 12 h
MAX_SESSIONS = 20          # au-delà, les sessions les plus anciennes sont oubliées
GARDEES = {"src_donnees", "src_resume", "traca_saisies"}


def _a_garder(cle: str) -> bool:
    """Fichiers (…_source, …_import) et réglages internes (« _… », jamais des clés de widget).
    Les clés de widget ne sont pas gardées : Streamlit refuse qu'on fixe certaines d'entre elles."""
    if cle.startswith("_memoire") or cle.startswith("_traca_"):  # identifiant, état de l'éditeur
        return False
    return cle in GARDEES or cle.startswith("_") or cle.endswith("_source") or cle.endswith("_import")


@st.cache_resource(show_spinner=False)
def _coffre() -> dict[str, tuple[float, dict]]:
    """Mémoire du serveur partagée par les sessions : {identifiant: (dernière utilisation, valeurs)}."""
    return {}


def _identifiant() -> str:
    ss = st.session_state
    sid = ss.get("_memoire_id") or st.query_params.get(PARAM) or uuid.uuid4().hex
    ss["_memoire_id"] = sid
    if st.query_params.get(PARAM) != sid:  # remis dans l'adresse (le changement de page peut l'effacer)
        st.query_params[PARAM] = sid
    return sid


def restaurer() -> None:
    """Au premier passage après une actualisation : remet les fichiers gardés pour cette adresse."""
    ss = st.session_state
    sid = _identifiant()
    if ss.get("_memoire_restauree"):
        return
    ss["_memoire_restauree"] = True
    garde = _coffre().get(sid)
    if garde:
        for cle, valeur in garde[1].items():
            if cle not in ss:
                ss[cle] = valeur


def sauvegarder() -> None:
    """En fin de passage : garde les fichiers et réglages de la session (références, pas de copie)."""
    coffre = _coffre()
    maintenant = time.time()
    coffre[_identifiant()] = (maintenant, {c: v for c, v in st.session_state.items() if _a_garder(c)})
    for sid, (quand, _) in list(coffre.items()):
        if maintenant - quand > DUREE:
            coffre.pop(sid, None)
    for sid in sorted(coffre, key=lambda s: coffre[s][0])[:-MAX_SESSIONS]:
        coffre.pop(sid, None)

