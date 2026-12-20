"""Page d'accueil : fichiers chargés, synthèse calculée, parcours en trois étapes et repères.

Tous les chiffres viennent des fichiers chargés pendant la session (rien n'est écrit en dur) ; les calculs
sont ceux des pages (traca/presentation/streamlit/calculs.py), déjà en cache si la page a été ouverte."""

import streamlit as st

from traca.application import conformite as cas_conf
from traca.domaine.controle_registre import HORS_REGISTRE
from traca.domaine import suivi_traca as stt
from traca.presentation.streamlit import calculs, ui
from traca.presentation.streamlit.format import fmt, pct

PAGES = "traca/presentation/streamlit/pages/"
ss = st.session_state

st.title("Traçabilité cacao", icon=":material/agriculture:")
ui.intro("Contrôle des registres OCEAN par rapport aux référentiels Rainforest Alliance et Fairtrade, complétion "
         "du registre, puis suivi des livraisons des planteurs. Les fichiers sources ne sont jamais modifiés : "
         "chaque résultat est une copie à télécharger.")


def _fichier(*cles: str) -> tuple[str, bytes] | None:
    """Premier fichier (nom, octets) gardé en session sous l'une des clés."""
    return next((ss[c] for c in cles if ss.get(c)), None)


registre = _fichier("conf_ocean_source", "src_reg_import", "compl_registre_source")
ra = _fichier("conf_ra_source", "gmr_source")
ft = _fichier("fairtrade_source")
donnees = ss.get("src_donnees")  # registre + livraisons de la dernière page « Livraisons » ouverte
a_livraisons = donnees is not None and len(donnees.liv) > 0

# ------------------------------------------------------------------ fichiers chargés
with ui.carte("accueil-etat", "Fichiers chargés",
              "Ils restent chargés quand vous changez de page, jusqu'à la fermeture de l'onglet"):
    with st.container(key="grille-fichiers"):
        cartes = [("Registre OCEAN", registre), ("Référentiel RA", ra), ("Référentiel Fairtrade", ft)]
        colonnes = st.columns(4)
        for col, (libelle, f) in zip(colonnes, cartes):
            with col, st.container(border=True, height="stretch"):
                st.markdown(f"**{libelle}**")
                if f:
                    st.caption(f[0])
                    st.badge(f"chargé · {fmt(calculs.nb_lignes(f[1]))} lignes", color="green",
                             icon=":material/check:")
                else:
                    st.badge("non chargé", color="gray")
        with colonnes[3], st.container(border=True, height="stretch"):
            st.markdown("**Livraisons**")
            if a_livraisons:
                st.caption(donnees.livraisons_nom or "fichiers de livraison")
                st.badge(f"chargé · {fmt(len(donnees.liv))} lignes", color="green", icon=":material/check:")
            else:
                st.badge("non chargé", color="gray")

# ------------------------------------------------------------------ synthèse (calculée)


def _manque(texte: str, page: str, libelle: str) -> None:
    """Carte grisée : quel fichier charger, et où."""
    st.caption(texte)
    st.page_link(PAGES + page, label=libelle, icon=":material/arrow_forward:")


with ui.carte("accueil-synthese", "Synthèse", "Calculée à partir des fichiers chargés"):
    with st.container(key="grille-synthese"):
        k1, k2, k3, k4 = st.columns(4)

        # 1 et 2 : conformité (registre OCEAN + au moins un référentiel, chargés sur la page Conformité)
        refs = {s: f for s, f in (("RA", ss.get("conf_ra_source")), ("FT", ss.get("fairtrade_source"))) if f}
        conf = None
        if ss.get("conf_ocean_source") and refs:
            choisies = ss.get("conf_verifs") or [v.nom for v in cas_conf.VERIFICATIONS]
            verifs = tuple(v.nom for v in cas_conf.VERIFICATIONS
                           if v.nom in choisies and v.referentiel in refs)
            utiles = {cas_conf.PAR_NOM[n].referentiel for n in verifs}
            fichiers = (("OCEAN", *ss["conf_ocean_source"]),) + tuple((s, *f) for s, f in refs.items()
                                                                       if s in utiles)
            if verifs:
                try:
                    conf = cas_conf.planteurs_conformes(calculs.conformite(fichiers, verifs))
                except (ValueError, KeyError) as exc:
                    k1.error(f"Contrôle impossible : {exc}", icon=":material/error:")
        with k1, st.container(border=True, height="stretch"):
            if conf and conf.total:
                taux = conf.conformes / conf.total
                st.metric("Planteurs conformes", f"{fmt(conf.conformes)} / {fmt(conf.total)}",
                          delta=ui.etiquette(ui.couleur_taux(taux), pct(taux)), delta_color=ui.couleur_taux(taux),
                          delta_arrow="off",
                          help="Planteurs OCEAN trouvés dans tous les référentiels contrôlés (exactement ou à un "
                               "format près).")
                st.caption(" · ".join(f"{s} : {fmt(n)} / {fmt(t)}" for s, (n, t) in conf.par_referentiel.items()))
            else:
                st.markdown("**Planteurs conformes**")
                _manque("Chargez le registre OCEAN et un référentiel RA ou Fairtrade.", "conformite.py",
                        "Conformité RA / FT")
        with k2, st.container(border=True, height="stretch"):
            if conf:
                n = conf.a_verifier
                st.metric("À vérifier", fmt(n), delta=ui.etiquette("orange", "codes trouvés à un format près") if n
                          else ui.etiquette("green", "aucun"),
                          delta_color="orange" if n else "green", delta_arrow="off",
                          help="Codes planteurs et plantations retrouvés seulement à un format près (tiret, zéro, "
                               "« P1 » / « P ») : gardés, mais à vérifier.")
            else:
                st.markdown("**À vérifier**")
                _manque("Calculé avec la conformité : registre OCEAN et un référentiel.", "conformite.py",
                        "Conformité RA / FT")

        # 3 et 4 : livraisons (registre + fichiers de livraison, chargés sur une page « Livraisons »)
        avec_registre = a_livraisons and len(donnees.reg) > 0
        with k3, st.container(border=True, height="stretch"):
            if avec_registre:
                controle = calculs.controle_livreurs(donnees.reg, donnees.liv)
                hors = controle[controle["Au registre"] == HORS_REGISTRE]
                poids = hors["Poids livré (kg)"].sum() if "Poids livré (kg)" in hors else 0
                st.metric("Livreurs hors registre", fmt(len(hors)),
                          delta=ui.etiquette("red", f"{fmt(poids)} kg livrés") if len(hors)
                          else ui.etiquette("green", "aucun"),
                          delta_color="red" if len(hors) else "green", delta_arrow="off",
                          help="Producteurs ayant livré sans être dans le registre, et poids qu'ils ont livré.")
            else:
                st.markdown("**Livreurs hors registre**")
                _manque("Chargez le registre OCEAN et les fichiers de livraison.", "controle_registre.py",
                        "Contrôle registre")
        with k4, st.container(border=True, height="stretch"):
            if avec_registre:
                lv = calculs.livre_vs_estimation(donnees.reg, donnees.liv)
                n = lv["alerte"]
                couleur = ("red" if lv["depasse"] else "orange") if n else "green"
                st.metric("Livré vs estimation", pct(lv["taux"]),
                          delta=ui.etiquette(couleur, f"{fmt(n)} planteur(s) ≥ {pct(stt.SEUIL, 0)}" if n
                                             else f"aucun planteur ≥ {pct(stt.SEUIL, 0)}"),
                          delta_color=couleur, delta_arrow="off",
                          help=f"{fmt(lv['livre'])} kg livrés pour {fmt(lv['estimation'])} kg estimés. "
                               f"{fmt(lv['depasse'])} planteur(s) au-delà de 100 %.")
            else:
                st.markdown("**Livré vs estimation**")
                _manque("Chargez le registre OCEAN et les fichiers de livraison.", "suivi_traca.py",
                        "SUIVI TRACA 25-26")

# ------------------------------------------------------------------ parcours
ETAPES = [
    ("1. Référentiels RA / FT", "Consulter les registres de certification tels qu'ils ont été transmis.",
     [("gmr.py", "Registre RA (GMR)", ":material/eco:"),
      ("fairtrade.py", "Registre Fairtrade", ":material/handshake:")]),
    ("2. Registre OCEAN", "Vérifier que chaque planteur et chaque plantation sont dans les référentiels, obtenir "
                          "un fichier propre, puis le compléter selon la référence.",
     [("conformite.py", "Conformité RA / FT", ":material/fact_check:"),
      ("rattachement.py", "Rattacher les parcelles", ":material/swap_horiz:"),
      ("sans_parcelle.py", "Producteurs sans parcelle", ":material/person_remove:"),
      ("completion.py", "Compléter le registre", ":material/playlist_add:"),
      ("registre.py", "Registre", ":material/groups:")]),
    ("3. Livraisons", "Contrôler les livraisons, repérer les livreurs hors registre et suivre ce que chaque "
                      "planteur a livré par rapport à son estimation.",
     [("livraisons.py", "Livraisons", ":material/inventory_2:"),
      ("controle_registre.py", "Contrôle registre", ":material/person_search:"),
      ("suivi_traca.py", "SUIVI TRACA 25-26", ":material/table_view:")]),
]
with ui.carte("accueil-parcours", "Par où commencer", "Dans l'ordre du traitement"):
    for colonne, (titre, texte, liens) in zip(st.columns(3), ETAPES):
        with colonne, st.container(border=True, height="stretch"):
            st.markdown(f"**{titre}**")
            st.caption(texte)
            for fichier, libelle, icone in liens:
                st.page_link(PAGES + fichier, label=libelle, icon=icone)

# ------------------------------------------------------------------ repères
with ui.carte("accueil-reperes", "Repères", "Ce qu'il faut savoir avant de commencer"):
    st.markdown(
        "- **Couleurs** : :green-badge[✓ conforme] :orange-badge[⚠ à vérifier] :red-badge[✕ anomalie] "
        ":blue-badge[ℹ information]. Le rose est réservé aux boutons.\n"
        "- **Un seul bouton principal par page** : c'est le fichier à remettre (fichier propre, registre "
        "complété, feuille SUIVI TRACA…).\n"
        "- **Codes** : comparés sans tenir compte des espaces ni des majuscules. Un code retrouvé seulement à un "
        "format près (tiret, zéro, « P1 » / « P ») est gardé mais signalé « à vérifier ».\n"
        "- **Vos fichiers sont lus dans la session** : l'application ne les envoie à aucun service extérieur.")
