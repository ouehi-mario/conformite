"""Page : feuilles d'origine du registre Fairtrade (« Producteurs » et « Plantations »).

Les deux onglets sont restitués sans modification. Le fichier choisi reste en session
(st.session_state["fairtrade_source"]) pour les traitements ultérieurs."""

from pathlib import Path

import streamlit as st

from traca.application import fairtrade as cas
from traca.presentation.streamlit import ui
from traca.presentation.streamlit.feuilles import afficher_feuilles, choisir_fichier


@st.cache_data(show_spinner="Lecture des feuilles…", max_entries=5)
def lire(data: bytes) -> dict:
    return cas.lire_feuilles_origine(data)


@st.cache_data(show_spinner="Extraction des feuilles…", max_entries=5)
def extraire(data: bytes) -> bytes:
    return cas.extraire_feuilles(data)


ui.intro("Registre Fairtrade : onglets « Producteurs » et « Plantations », affichés tels quels.")

nom_fichier, data = choisir_fichier("fairtrade", "Fichier Fairtrade", "Registre Fairtrade (Producteurs, Plantations)",
                                    cas.fichiers_du_poste,
                                    "Importez le registre Fairtrade (onglets « Producteurs » et « Plantations »).")
try:
    feuilles = lire(data)
except Exception as exc:  # noqa: BLE001
    st.error(str(exc), title="Lecture impossible")
    st.stop()

afficher_feuilles(list(feuilles.values()), nom_fichier, "fairtrade", lambda: extraire(data),
                  "Télécharger les 2 feuilles d'origine (Excel)", f"{Path(nom_fichier).stem} - feuilles.xlsx")
