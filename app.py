"""Point d'entrée : outils de traçabilité cacao (contrôle des livreurs, conformité et complétion du registre)."""

from datetime import date
from pathlib import Path

import streamlit as st

from traca.presentation.streamlit import habillage, memoire
from traca.presentation.streamlit.format import campagne, date_du_jour

st.set_page_config(page_title="Traçabilité cacao", page_icon=":material/agriculture:", layout="wide")
st.logo(str(Path(__file__).parent / "static" / "logo_ocean.png"), size="large")

# Style des cartes (blanches, en dégradé, frise) : voir habillage.py. Couleurs et police : .streamlit/config.toml.
st.html(habillage.CSS)

# Le chien (static/chien.png, servi grâce à enableStaticServing) reste dans le coin bas de la barre
# latérale, petit et immobile (léger sautillement) : il ne passe plus sur le contenu. Masqué sur petit écran
# et quand la barre latérale est repliée. Plus d'animation si le système demande moins de mouvements.
#
# Imports de fichiers : Streamlit n'affiche ces textes qu'en anglais (« Upload », « 200MB per file ») ;
# ils sont remplacés ici par leur version française.
st.html("""
<style>
[data-testid="stSidebar"][aria-expanded="true"]::after {
    content: "";
    position: absolute;
    left: 1rem;
    bottom: 0.75rem;
    height: min(18vh, 150px);
    aspect-ratio: 498 / 752;
    background: url("app/static/chien.png") center bottom / contain no-repeat;
    opacity: 0.85;
    pointer-events: none;
    transform-origin: 50% 100%;
    animation: chien-sautille 1.6s ease-in-out infinite;
}
@keyframes chien-sautille {
    0%, 100% { transform: translateY(0)     scale(1.03, 0.97); }
    50%      { transform: translateY(-6px)  scale(1, 1); }
}
@media (max-height: 640px), (max-width: 900px) {
    [data-testid="stSidebar"]::after { display: none; }
}
@media (prefers-reduced-motion: reduce) {
    [data-testid="stSidebar"]::after { animation: none; }
}
[data-testid="stFileUploaderDropzone"] button * { font-size: 0; }
[data-testid="stFileUploaderDropzone"] button::after { content: "Importer"; font-size: 0.875rem; }
[data-testid="stFileUploaderDropzoneInstructions"] * { font-size: 0; }
[data-testid="stFileUploaderDropzoneInstructions"]::after {
    content: "Excel · 200 Mo max. par fichier"; font-size: 0.75rem; opacity: 0.7;
}
</style>
""")

# Fichiers gardés malgré l'actualisation du navigateur (F5) : voir memoire.py.
memoire.restaurer()

# Menu : accueil, puis dans l'ordre du traitement : référentiels -> registre (contrôle, complétion) -> livraisons.
page = st.navigation(
    {
        "": [
            st.Page(
                "traca/presentation/streamlit/pages/accueil.py",
                title="Accueil",
                default=True,
                icon=":material/home:",
                help="À quoi sert l'application, fichiers déjà chargés et parcours en trois étapes.",
            ),
        ],
        "1. Référentiels RA / FT": [
            st.Page(
                "traca/presentation/streamlit/pages/gmr.py",
                title="Registre RA (GMR)",
                icon=":material/eco:",
                help="Registre des membres du groupe Rainforest Alliance (annexe S13) : onglets 1. exploitation "
                     "agricole, 2. produit agricole certifié et 3. unité agricole, restitués sans modification.",
            ),
            st.Page(
                "traca/presentation/streamlit/pages/fairtrade.py",
                title="Registre Fairtrade",
                icon=":material/handshake:",
                help="Registre Fairtrade : onglets « Producteurs » et « Plantations », restitués sans modification.",
            ),
        ],
        "2. Registre OCEAN": [
            st.Page(
                "traca/presentation/streamlit/pages/conformite.py",
                title="Conformité RA / FT",
                icon=":material/fact_check:",
                help="Les codes planteurs et plantations du registre OCEAN sont-ils dans les référentiels "
                     "Rainforest Alliance et Fairtrade ? Absents, doublons, codes suspects, nombre d'unités.",
            ),
            st.Page(
                "traca/presentation/streamlit/pages/rattachement.py",
                title="Rattacher les parcelles",
                icon=":material/swap_horiz:",
                help="Parcelles de « Per farm » rangées sous un autre planteur que celui de leur code plantation : "
                     "rattachement au bon planteur quand la superficie et le GPS du RA le confirment, liste des "
                     "parcelles à vérifier, totaux de « Per farmer » recalculés.",
            ),
            st.Page(
                "traca/presentation/streamlit/pages/sans_parcelle.py",
                title="Producteurs sans parcelle",
                icon=":material/person_remove:",
                help="Producteurs de « Per farmer » sans parcelle dans « Per farm », et parcelles de « Per farm » "
                     "sans producteur dans « Per farmer » (même registre OCEAN) : choix de ceux à retirer et copie "
                     "du registre sans eux.",
            ),
            st.Page(
                "traca/presentation/streamlit/pages/completion.py",
                title="Compléter le registre",
                icon=":material/playlist_add:",
                help="Ajoute au registre OCEAN les colonnes de la référence (REFERENCE_REGISTRE_OCEAN) qui lui "
                     "manquent, et les remplit ; les colonnes déjà présentes ne sont pas touchées.",
            ),
            st.Page(
                "traca/presentation/streamlit/pages/registre.py",
                title="Registre",
                icon=":material/groups:",
                help="Registre des planteurs (tableau Par_planteur) : surfaces, estimations, sections, "
                     "avec contrôles de saisie et répartition par section.",
            ),
        ],
        "3. Livraisons": [
            st.Page(
                "traca/presentation/streamlit/pages/livraisons.py",
                title="Livraisons",
                icon=":material/inventory_2:",
                help="Lignes de livraison (tableau OCEAN) : filtres par lot, exportateur et période, "
                     "contrôles (hors registre, doublons, Farm_ID) et synthèses.",
            ),
            st.Page(
                "traca/presentation/streamlit/pages/controle_registre.py",
                title="Contrôle registre",
                icon=":material/person_search:",
                help="Les producteurs qui ont livré sont-ils dans le registre ? Liste des livreurs hors "
                     "registre, code du registre suggéré, détail de leurs livraisons et bilan par lot.",
            ),
            st.Page(
                "traca/presentation/streamlit/pages/suivi_traca.py",
                title="SUIVI TRACA 25-26",
                icon=":material/table_view:",
                help="Reproduction de la feuille « SUIVI TRACA 25-26 » : une ligne par planteur, un bloc "
                     "par chargement (date, poids, sacs, N° BA). Sacs et N° BA se saisissent ici.",
            ),
        ],
    },
    position="sidebar",  # menu vertical à gauche, comme le modèle
)

aujourd_hui = date.today()
with st.sidebar:
    with st.container(horizontal=True, vertical_alignment="center"):
        st.html(f'<span class="lec-campagne">Campagne {campagne(aujourd_hui)}</span>')

        def _actualiser() -> None:
            st.cache_data.clear()  # les fichiers gardés en session restent chargés ; seuls les calculs sont refaits

        st.button("Actualiser", icon=":material/refresh:", type="tertiary", on_click=_actualiser,
                  help="Refait les calculs (vide le cache des calculs). Les fichiers chargés restent chargés, "
                       "y compris après une actualisation du navigateur (F5).")

st.html(f'<p class="lec-date">{date_du_jour(aujourd_hui)}</p>')
if page.title != "Accueil":  # la page d'accueil affiche son propre titre
    st.title(page.title, icon=page.icon)
try:
    page.run()
finally:  # même si la page s'arrête (st.stop) ou se relance (st.rerun)
    memoire.sauvegarder()
