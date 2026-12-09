"""Point d'entrée : outils de traçabilité cacao (remplissage registre + suivi des livraisons)."""

from pathlib import Path

import streamlit as st

from traca.presentation.streamlit import habillage

st.set_page_config(page_title="Traçabilité cacao", page_icon=":material/agriculture:", layout="wide")
st.logo(str(Path(__file__).parent / "static" / "logo.svg"), size="large")

# Style des cartes (blanches, en dégradé, frise) : voir habillage.py. Couleurs et police : .streamlit/config.toml.
st.html(habillage.CSS)

# Le chien animé (static/chien.png, servi grâce à enableStaticServing) est dessiné derrière le
# contenu : il traverse l'écran en sautillant de droite à gauche, se retourne hors de l'écran et
# revient (aller-retour de 40 s). Désactivé si le système demande moins d'animations.
st.html("""
<style>
.stApp {
    isolation: isolate;  /* le chien (z-index -1) reste au-dessus du fond mais sous le contenu */
}
.stApp::before {
    content: "";
    position: fixed;
    left: 0;
    bottom: 2vh;
    height: min(38vh, 340px);
    aspect-ratio: 498 / 752;  /* largeur ≈ 25vh */
    background: url("app/static/chien.png") center bottom / contain no-repeat;
    opacity: 0.6;
    z-index: -1;
    pointer-events: none;
    transform-origin: 50% 100%;
    /* traversée (translate + scale pour se retourner) et sautillements (transform) se combinent */
    animation:
        chien-traverse 40s linear infinite,
        chien-sautille 1.3s ease-in-out infinite;
    filter: drop-shadow(0 1vh 0.8vh rgba(58, 63, 99, 0.25));
}
@keyframes chien-traverse {
    0%    { translate: 100vw 0;  scale: 1 1; }    /* entre par la droite, regarde à gauche */
    49%   { translate: -26vh 0;  scale: 1 1; }    /* sorti à gauche */
    50%   { translate: -26vh 0;  scale: -1 1; }   /* se retourne hors de l'écran */
    99%   { translate: 100vw 0;  scale: -1 1; }   /* ressort à droite */
    100%  { translate: 100vw 0;  scale: 1 1; }
}
@keyframes chien-sautille {
    0%   { transform: translateY(0)    rotate(0deg)  scale(1.05, 0.94); }  /* au sol, écrasé */
    20%  { transform: translateY(-2vh) rotate(-3deg) scale(0.97, 1.04); }  /* s'élance */
    50%  { transform: translateY(-6vh) rotate(-5deg) scale(1, 1); }        /* en l'air */
    80%  { transform: translateY(-1vh) rotate(1deg)  scale(0.98, 1.03); }  /* redescend */
    100% { transform: translateY(0)    rotate(0deg)  scale(1.05, 0.94); }  /* atterrit */
}
@media (prefers-reduced-motion: reduce) {
    .stApp::before { animation: none; left: auto; right: 3vw; }
}
</style>
""")

page = st.navigation(
    [
        st.Page(
            "traca/presentation/streamlit/pages/suivi.py",
            title="Suivi des livraisons",
            icon=":material/local_shipping:",
            default=True,
            help="Compare les livraisons (lots d'export) au registre des planteurs : taux de "
                 "livraison, dépassements, hors registre et anomalies.",
        ),
        st.Page(
            "traca/presentation/streamlit/pages/controle_registre.py",
            title="Contrôle registre",
            icon=":material/person_search:",
            help="Les producteurs qui ont livré sont-ils dans le registre ? Liste des livreurs hors "
                 "registre, code du registre suggéré, détail de leurs livraisons et bilan par lot.",
        ),
        st.Page(
            "traca/presentation/streamlit/pages/conformite.py",
            title="Conformité RA / FT",
            icon=":material/fact_check:",
            help="Les codes planteurs et plantations du registre OCEAN sont-ils dans les référentiels "
                 "Rainforest Alliance et Fairtrade ? Absents, doublons, codes suspects, nombre d'unités.",
        ),
        st.Page(
            "traca/presentation/streamlit/pages/completion.py",
            title="Compléter le registre",
            icon=":material/playlist_add:",
            help="Ajoute au registre OCEAN les colonnes de la référence (REFERENCE_REGISTRE_OCEAN) qui lui "
                 "manquent, et les remplit ; les colonnes déjà présentes ne sont pas touchées.",
        ),
        st.Page(
            "traca/presentation/streamlit/pages/suivi_traca.py",
            title="SUIVI TRACA 25-26",
            icon=":material/table_view:",
            help="Reproduction de la feuille « SUIVI TRACA 25-26 » : une ligne par planteur, un bloc "
                 "par chargement (date, poids, sacs, N° BA). Sacs et N° BA se saisissent ici.",
        ),
        st.Page(
            "traca/presentation/streamlit/pages/registre.py",
            title="Registre",
            icon=":material/groups:",
            help="Registre des planteurs (tableau Par_planteur) : surfaces, estimations, sections, "
                 "avec contrôles de saisie et répartition par section.",
        ),
        st.Page(
            "traca/presentation/streamlit/pages/livraisons.py",
            title="Livraisons",
            icon=":material/inventory_2:",
            help="Lignes de livraison (tableau OCEAN) : filtres par lot, exportateur et période, "
                 "contrôles (hors registre, doublons, Farm_ID) et synthèses.",
        ),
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
        st.Page(
            "traca/presentation/streamlit/pages/remplissage.py",
            title="Remplissage par planteur",
            icon=":material/table_edit:",
            help="Remplit la feuille « par planteur » à partir de « par plantation » et "
                 "produit un nouveau fichier Excel.",
        ),
    ],
    position="sidebar",  # menu vertical à gauche, comme le modèle
)

st.title(page.title, icon=page.icon)
page.run()
