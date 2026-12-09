"""Page : conformité du registre OCEAN aux référentiels Rainforest Alliance (RA) et Fairtrade (FT).

Les codes planteurs et plantations d'OCEAN sont recherchés dans les référentiels ; les fichiers
sources sont seulement lus. Logique : traca.domaine.conformite / traca.application.conformite."""

from datetime import date
from pathlib import Path

import streamlit as st

from traca.application import conformite as cas
from traca.domaine.conformite import (A_ABSENT, A_DOUBLON, A_FORMAT, A_REF_SEUL, A_SUSPECT, ABSENT,
                                      FORMAT_DIFFERENT, TROUVE)
from traca.presentation.streamlit import habillage as hb
from traca.presentation.streamlit.feuilles import XLSX, choisir_fichier
from traca.presentation.streamlit.format import fmt

# Clés de session : le fichier Fairtrade est partagé avec la page « Registre Fairtrade ».
CLES = {"OCEAN": "conf_ocean", "RA": "conf_ra", "FT": "fairtrade"}
TITRES = {"OCEAN": "Registre OCEAN", "RA": "Référentiel RA", "FT": "Référentiel Fairtrade"}
AIDES = {"OCEAN": "Importez le registre OCEAN (onglets « Per farmer » et « Per farm »).",
         "RA": "Importez le registre RA (onglets « 1. l'exploitation agricole » et « 3. Unité agricole »).",
         "FT": "Importez le registre Fairtrade (onglets « Producteurs » et « Plantations »)."}
ORDRE_TYPES = [A_ABSENT, A_FORMAT, A_DOUBLON, A_SUSPECT, A_REF_SEUL]


@st.cache_data(show_spinner="Comparaison des codes…", max_entries=5)
def calculer(fichiers: tuple, verifications: tuple) -> cas.Resultat:
    """fichiers : ((source, nom, octets), …)."""
    return cas.controler({s: d for s, _, d in fichiers}, {s: n for s, n, _ in fichiers}, list(verifications))


st.caption("Chaque code planteur et plantation du registre OCEAN est recherché dans les référentiels RA et "
           "Fairtrade. Les codes sont comparés espaces et casse ignorés ; un code retrouvé seulement à un format "
           "près (tirets, zéros…) est une anomalie. Les fichiers sources ne sont jamais modifiés.")

choix = st.pills("Vérifications à faire", [v.nom for v in cas.VERIFICATIONS],
                 format_func=lambda n: cas.PAR_NOM[n].libelle, selection_mode="multi",
                 default=[v.nom for v in cas.VERIFICATIONS], key="conf_verifs")
if not choix:
    st.info("Choisissez au moins une vérification.", icon=":material/checklist:")
    st.stop()
choix = [v.nom for v in cas.VERIFICATIONS if v.nom in choix]  # ordre fixe

# ------------------------------------------------------------------ fichiers
besoins = cas.sources_necessaires(choix)
fichiers = []
for col, s in zip(st.columns(len(besoins)), besoins):
    with col:
        prec = f"_{CLES[s]}_local"
        if prec not in st.session_state and cas.FICHIERS_DEFAUT[s].exists():
            st.session_state[prec] = str(cas.FICHIERS_DEFAUT[s])  # fichier validé pour le contrôle
        nom, data = choisir_fichier(CLES[s], TITRES[s], TITRES[s], cas.FICHIERS_DU_POSTE[s], AIDES[s])
        fichiers.append((s, nom, data))

try:
    res = calculer(tuple(fichiers), tuple(choix))
except (ValueError, KeyError) as exc:
    st.error(str(exc), title="Lecture impossible", icon=":material/error:")
    st.stop()

presence = [v for v in res.verifications if not v.nombres]
unites = next((v for v in res.verifications if v.nombres), None)

# ------------------------------------------------------------------ verdict
problemes = []
for v in presence:
    s = res.comparaisons[v.nom].synthese
    n_pb = s["Absents du référentiel"] + s["Trouvés à un format près"]
    if n_pb:
        problemes.append(f"**{v.libelle}** : {fmt(s['Absents du référentiel'])} absent(s)"
                         + (f", {fmt(s['Trouvés à un format près'])} à un format près" if s["Trouvés à un format près"] else ""))
    if s["Codes en doublon OCEAN"] + s["Codes en doublon référentiel"]:
        problemes.append(f"**{v.libelle}** : {fmt(s['Codes en doublon OCEAN'] + s['Codes en doublon référentiel'])} "
                         "code(s) en doublon")
if res.ecarts_unites is not None and len(res.ecarts_unites):
    problemes.append(f"**{unites.libelle}** : {fmt(len(res.ecarts_unites))} planteur(s) n'ont pas le même nombre "
                     "de plantations dans OCEAN et dans le RA")
if problemes:
    st.warning("  \n".join(problemes), title="Écarts entre OCEAN et les référentiels", icon=":material/rule:")
else:
    st.success("Tous les codes OCEAN contrôlés figurent dans les référentiels, sans doublon.",
               title="Registre conforme", icon=":material/verified:")

with st.container(horizontal=True):
    st.download_button(
        "Télécharger le rapport de conformité (Excel)", lambda: cas.exporter(res),
        f"Controle_OCEAN_RA_FT_{date.today():%Y-%m-%d}.xlsx", mime=XLSX, type="primary",
        icon=":material/download:", on_click="ignore", key="conf_export",
        help="Onglet Synthèse (avec les fichiers et colonnes comparés) et un onglet par vérification choisie, "
             "listant chaque anomalie avec les numéros de ligne Excel.")
    if res.absents is not None and len(res.absents):
        refs = cas.refs_planteurs(res)
        st.download_button(
            f"Exporter les {fmt(len(res.absents))} planteurs absents du {' et du '.join(refs)} (Excel)",
            lambda: cas.exporter_absents(res),
            f"Planteurs_absents_{'_'.join(refs)}_{date.today():%Y-%m-%d}.xlsx", mime=XLSX,
            icon=":material/person_off:", on_click="ignore", key="conf_export_absents",
            help=f"Planteurs d'OCEAN « Per farmer » absents à la fois du {' et du '.join(refs)} : colonnes "
                 "d'origine, ligne Excel et nombre de plantations dans OCEAN.")

# ------------------------------------------------------------------ nouveau registre OCEAN
if res.retraits is not None and len(res.retraits):
    nom_ocean, data_ocean = next((n, d) for s, n, d in fichiers if s == "OCEAN")
    motifs = res.retraits["Motif du retrait"].value_counts()
    with st.container(key="carte-conf-registre"):
        hb.entete_carte("Nouveau registre OCEAN",
                        f"{fmt(len(res.retraits))} planteurs retirés ("
                        + ", ".join(f"{fmt(n)} : {m}" for m, n in motifs.items())
                        + ") · chaque planteur gardé a au moins une plantation · le fichier d'origine n'est pas modifié")
        with st.expander("Planteurs retirés", icon=":material/playlist_remove:"):
            st.caption(f"{fmt(len(res.plantations_retirees))} plantation(s) retirée(s) avec eux.")
            st.dataframe(res.retraits, hide_index=True, alt="Planteurs retirés du nouveau registre OCEAN")

        with st.container(horizontal=True):
            st.download_button(
                "Exporter le nouveau registre OCEAN (Excel)", lambda: cas.nouveau_registre(res, data_ocean),
                f"{Path(nom_ocean).stem} - sans absents RA FT.xlsx", mime=XLSX, type="primary",
                icon=":material/playlist_remove:", on_click="ignore", key="conf_export_registre",
                help="Copie du registre OCEAN sans les planteurs retirés. Seul l'onglet des planteurs est réécrit ; "
                     "formules, filtre et mises en forme sont recalés.")
            if st.button("Compléter ce registre selon la référence", icon=":material/playlist_add:",
                         key="conf_vers_completion",
                         help="Ouvre la page « Compléter le registre » avec ce nouveau registre déjà chargé."):
                # passé à la page de complétion comme un fichier importé
                st.session_state["compl_registre_source"] = (f"{Path(nom_ocean).stem} - sans absents RA FT.xlsx",
                                                             cas.nouveau_registre(res, data_ocean))
                st.session_state["_compl_registre_importe"] = True
                st.switch_page("traca/presentation/streamlit/pages/completion.py")

# ------------------------------------------------------------------ indicateurs
with st.container(horizontal=True):
    for v in presence:
        s = res.comparaisons[v.nom].synthese
        st.metric(v.libelle, f"{s['Taux de conformité']:.1%}", border=True,
                  help=f"{fmt(s['Trouvés'])} code(s) OCEAN trouvé(s) sur {fmt(s['Codes OCEAN distincts'])} · "
                       f"{fmt(s['Absents du référentiel'])} absent(s) · "
                       f"{fmt(s['Seulement dans le référentiel'])} seulement dans le référentiel")
    if res.ecarts_unites is not None:
        st.metric(unites.libelle, fmt(len(res.ecarts_unites)), border=True,
                  help="Planteurs dont le nombre de plantations OCEAN diffère du nombre d'unités du RA")

if not res.synthese.empty:
    with st.container(key="carte-conf-synthese"):
        hb.entete_carte("Synthèse", "Une ligne par vérification · taux = codes trouvés exactement ÷ codes OCEAN "
                                    "distincts")
        st.dataframe(
            res.synthese.set_index("Vérification"), alt="Synthèse des vérifications de conformité",
            column_config={"Taux de conformité": st.column_config.ProgressColumn(
                "Taux de conformité", format="percent", min_value=0.0, max_value=1.0)})

# ------------------------------------------------------------------ détail
with st.container(key="carte-conf-detail"):
    hb.entete_carte("Détail des anomalies", "Valeurs telles qu'écrites dans les fichiers · « Lignes » = numéros de "
                                            "ligne dans Excel")
    for i, (onglet, v) in enumerate(zip(st.tabs([v.libelle for v in res.verifications]), res.verifications)):
        with onglet:
            st.caption(v.explication)
            if v.nombres:
                e = res.ecarts_unites
                if e.empty:
                    st.success("Chaque planteur a autant de plantations dans OCEAN que d'unités dans le RA.",
                               icon=":material/check_circle:")
                    continue
                sans = int((e["Plantations OCEAN"] == 0).sum())
                st.markdown(f"**{fmt(len(e))} planteur(s)** avec un écart, dont **{fmt(sans)}** sans aucune "
                            f"plantation dans OCEAN · {fmt(-e.loc[e['Écart'] < 0, 'Écart'].sum())} unité(s) du RA "
                            f"absentes d'OCEAN, {fmt(e.loc[e['Écart'] > 0, 'Écart'].sum())} plantation(s) OCEAN en plus.")
                st.dataframe(e, hide_index=True, height=420, alt=f"Écarts du nombre d'unités ({v.libelle})")
                continue
            comp = res.comparaisons[v.nom]
            a = comp.anomalies
            compte = a["Type d'anomalie"].value_counts()
            types = [t for t in ORDRE_TYPES if compte.get(t, 0)]
            if not types:
                st.success("Aucune anomalie.", icon=":material/check_circle:")
            else:
                garder = st.pills("Types d'anomalie", types, selection_mode="multi",
                                  default=[t for t in types if t != A_REF_SEUL] or types,
                                  format_func=lambda t, c=compte: f"{t} ({fmt(c[t])})", key=f"conf_types_{i}")
                vue = a[a["Type d'anomalie"].isin(garder or [])]
                st.dataframe(vue, hide_index=True, height=420, alt=f"Anomalies : {v.libelle}",
                             column_config={"Détail": st.column_config.TextColumn(width="large")})
                st.caption(f"{fmt(len(vue))} anomalie(s) affichée(s) sur {fmt(len(a))}")
            with st.expander(f"Statut des {fmt(len(comp.statuts))} codes OCEAN", icon=":material/list:"):
                statut = st.segmented_control("Statut", [TROUVE, FORMAT_DIFFERENT, ABSENT, "Tous"], default="Tous",
                                              required=True, key=f"conf_statut_{i}")
                st.dataframe(comp.statuts if statut == "Tous" else comp.statuts[comp.statuts["Statut"] == statut],
                             hide_index=True, height=360, alt=f"Statut des codes OCEAN : {v.libelle}")

with st.expander("Fichiers, onglets et colonnes comparés", icon=":material/description:"):
    st.dataframe(res.sources, hide_index=True, alt="Fichiers, onglets et colonnes lus pour le contrôle")
