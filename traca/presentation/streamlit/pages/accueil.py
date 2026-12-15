"""Page d'accueil : à quoi sert l'application, fichiers déjà chargés et parcours en trois étapes."""

import streamlit as st

from traca.presentation.streamlit import ui

PAGES = "traca/presentation/streamlit/pages/"

st.title("Traçabilité cacao", icon=":material/agriculture:")
ui.intro("Contrôle des registres OCEAN par rapport aux référentiels Rainforest Alliance et Fairtrade, complétion "
         "du registre, puis suivi des livraisons des planteurs. Les fichiers sources ne sont jamais modifiés : "
         "chaque résultat est une copie à télécharger.")

# ------------------------------------------------------------------ fichiers chargés (session en cours)
ss = st.session_state


def _nom(cle: str) -> str | None:
    valeur = ss.get(cle)
    return valeur[0] if valeur else None


registre = _nom("conf_ocean_source") or _nom("src_reg_import") or _nom("compl_registre_source")
livraisons = len(ss.get("src_liv_import", ())) or (1 if str(ss.get("_src_dossier") or "").strip() else 0)
etats = [
    ("Registre OCEAN", registre),
    ("Référentiel RA", _nom("conf_ra_source") or _nom("gmr_source")),
    ("Référentiel Fairtrade", _nom("fairtrade_source")),
    ("Livraisons", f"{livraisons} fichier(s)" if ss.get("src_liv_import") else ("dossier choisi" if livraisons else None)),
]
with ui.carte("accueil-etat", "Fichiers chargés", "Ils restent chargés quand vous changez de page, jusqu'à la "
                                                  "fermeture de l'onglet"):
    with st.container(horizontal=True):
        for libelle, nom in etats:
            st.metric(libelle, "Chargé" if nom else "—", border=True, delta=nom or "non chargé",
                      delta_color="green" if nom else "gray", delta_arrow="off")

# ------------------------------------------------------------------ parcours
ETAPES = [
    ("1. Référentiels RA / FT", "Consulter les registres de certification tels qu'ils ont été transmis.",
     [("gmr.py", "Registre RA (GMR)", ":material/eco:"),
      ("fairtrade.py", "Registre Fairtrade", ":material/handshake:")]),
    ("2. Registre OCEAN", "Vérifier que chaque planteur et chaque plantation sont dans les référentiels, obtenir "
                          "un fichier propre, puis le compléter selon la référence.",
     [("conformite.py", "Conformité RA / FT", ":material/fact_check:"),
      ("completion.py", "Compléter le registre", ":material/playlist_add:"),
      ("registre.py", "Registre", ":material/groups:")]),
    ("3. Livraisons", "Contrôler les livraisons, repérer les livreurs hors registre et suivre ce que chaque "
                      "planteur a livré par rapport à son estimation.",
     [("livraisons.py", "Livraisons", ":material/inventory_2:"),
      ("controle_registre.py", "Contrôle registre", ":material/person_search:"),
      ("suivi_traca.py", "SUIVI TRACA 25-26", ":material/table_view:")]),
]
st.subheader("Par où commencer")
for colonne, (titre, texte, liens) in zip(st.columns(3), ETAPES):
    with colonne, st.container(border=True, height="stretch"):
        st.markdown(f"**{titre}**")
        st.caption(texte)
        for fichier, libelle, icone in liens:
            st.page_link(PAGES + fichier, label=libelle, icon=icone)

# ------------------------------------------------------------------ repères
with ui.carte("accueil-reperes", "Repères", "Ce qu'il faut savoir avant de commencer"):
    st.markdown(
        "- **Couleurs** : :green[vert] = conforme, :orange[orange] = à vérifier, :red[rouge] = anomalie. "
        "Le rose est réservé aux boutons.\n"
        "- **Un seul bouton principal par page** : c'est le fichier à remettre (fichier propre, registre "
        "complété, feuille SUIVI TRACA…).\n"
        "- **Codes** : comparés sans tenir compte des espaces ni des majuscules. Un code retrouvé seulement à un "
        "format près (tiret, zéro, « P1 » / « P ») est gardé mais signalé « à vérifier ».\n"
        "- **Vos fichiers sont lus sur ce poste** : l'application ne les envoie à aucun service extérieur.")
