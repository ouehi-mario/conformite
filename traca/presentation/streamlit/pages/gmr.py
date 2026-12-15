"""Page : feuilles d'origine du registre des membres du groupe Rainforest Alliance (GMR, annexe S13).

Les onglets « 1. l'exploitation agricole », « 2. Produit agricole certifié » et « 3. Unité agricole »
sont restitués sans modification. Le fichier choisi reste en session (st.session_state["gmr_source"])
pour les traitements ultérieurs."""

from pathlib import Path

import streamlit as st

from traca.application import gmr as cas
from traca.presentation.streamlit import ui
from traca.presentation.streamlit.feuilles import afficher_feuilles, choisir_fichier


@st.cache_data(show_spinner="Lecture des feuilles…", max_entries=5)
def lire(data: bytes) -> dict:
    return cas.lire_feuilles_origine(data)


@st.cache_data(show_spinner="Extraction des feuilles…", max_entries=5)
def extraire(data: bytes) -> bytes:
    return cas.extraire_feuilles(data)


ui.intro("Registre des membres du groupe Rainforest Alliance (GMR, annexe S13) : onglets « 1. l'exploitation agricole », « 2. produit agricole certifié » et « 3. unité agricole », affichés tels quels.")

nom_fichier, data = choisir_fichier("gmr", "Fichier GMR", "Registre des membres du groupe (GMR, annexe S13)",
                                    cas.fichiers_du_poste,
                                    "Importez le registre des membres du groupe (fichier GMR exporté pour "
                                    "Rainforest Alliance).")
try:
    feuilles = lire(data)
except Exception as exc:  # noqa: BLE001
    st.error(str(exc), title="Lecture impossible")
    st.stop()

afficher_feuilles(list(feuilles.values()), nom_fichier, "gmr", lambda: extraire(data),
                  "Télécharger les 3 feuilles d'origine (Excel)", f"{Path(nom_fichier).stem} - feuilles 1-2-3.xlsx")
