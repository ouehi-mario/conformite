"""Page : les producteurs qui ont livré sont-ils dans le registre ?"""

import pandas as pd
import streamlit as st

from traca.application import gmr as cas_gmr
from traca.application import sources
from traca.application import suivi as cas
from traca.application.conformite import FICHIERS_DU_POSTE
from traca.domaine.controle_registre import AU_REGISTRE, HORS_REGISTRE
from traca.presentation.streamlit import habillage as hb
from traca.presentation.streamlit.format import fmt, pct
from traca.presentation.streamlit import ui
from traca.presentation.streamlit.feuilles import choisir_fichier
from traca.presentation.streamlit.source import Accueil, choisir_source

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SUGG = "Code registre suggéré"


@st.cache_data(show_spinner="Contrôle des livreurs…", max_entries=10)
def controler(reg: pd.DataFrame, liv: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    return cas.controler_livreurs(reg, liv), cas.hors_registre_lot_par_lot(reg, liv)


@st.cache_data(show_spinner="Lecture du registre RA…", max_entries=3)
def registre_ra(data: bytes) -> pd.DataFrame:
    return cas_gmr.registre_pour_controle(data)


@st.cache_data(show_spinner=False, max_entries=10)
def rapprocher(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    return sources.rapprocher(reg, liv)


@st.cache_data(show_spinner=False, max_entries=10)
def non_livreurs(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    return cas.sans_livraison(reg, liv)


ui.intro("Les producteurs qui ont livré sont-ils dans le registre ? Livreurs hors registre avec le code du registre suggéré, détail de leurs livraisons, planteurs sans livraison et bilan par lot.")

OCEAN, RA = "Registre OCEAN", "Registre RA"
reference = st.segmented_control(
    "Registre de contrôle", [OCEAN, RA], default=OCEAN, required=True, key="cr_reference",
    help="Registre OCEAN : planteurs de « Per farmer ». Registre RA : membres du registre Rainforest Alliance "
         "(annexe S13, onglet « 1. l'exploitation agricole ») ; les codes écrits autrement (CL-0001 / CL_0001) "
         "sont rapprochés.")
src = choisir_source(registre_requis=reference == OCEAN, livraisons_requises=True, accueil=Accueil(
    "Contrôle registre", [
        "les producteurs qui ont livré sans être dans le registre, avec le code du registre suggéré ;",
        "le détail des livraisons de chaque producteur ;",
        "les planteurs du registre qui n'ont pas livré, et le bilan hors registre par lot."]))
reg, liv, nom_source = src.reg, src.liv, src.nom
if reference == RA:
    ss = st.session_state
    if not ss.get("conf_ra_source") and ss.get("gmr_source"):  # RA déjà chargé sur la page Registre RA (GMR)
        ss["conf_ra_source"], ss["_conf_ra_importe"] = ss["gmr_source"], True
    nom_ra, data_ra = choisir_fichier("conf_ra", "Registre RA", "Registre RA", FICHIERS_DU_POSTE["RA"],
                                      "Importez le registre RA (annexe S13 : onglets 1, 2 et 3).")
    try:
        reg = registre_ra(data_ra)
    except (ValueError, KeyError) as exc:
        st.error(str(exc), title="Lecture du registre RA impossible", icon=":material/error:")
        st.stop()
    liv = rapprocher(reg, liv)  # codes livrés écrits autrement qu'au RA (CL-0001 / CL_0001)
    nom_source = f"registre RA {nom_ra} + {src.livraisons_nom} de livraison"
    st.caption(f"Contrôle par rapport au **registre RA** « {nom_ra} » : {fmt(reg['code'].nunique())} membres. "
               "« Au registre » = membre du RA.")

# ------------------------------------------------------------------ période contrôlée (lots)
lots_tries = liv.groupby("lot")["date"].min().sort_values().index.tolist()
lots = st.multiselect("Lots d'export contrôlés", lots_tries, placeholder="Tous les lots", key="cr_lots")
if lots:
    liv = liv[liv["lot"].isin(lots)]

controle, par_lot = controler(reg, liv)
au = controle[controle["Au registre"] == AU_REGISTRE]
hors = controle[controle["Au registre"] == HORS_REGISTRE]
poids_total = controle["Poids livré (kg)"].sum()
poids_hors = hors["Poids livré (kg)"].sum()
avec_sugg = hors[hors[SUGG] != ""]
sans = non_livreurs(reg, liv)
nb_reg = reg["code"].nunique()
dans_lots = " dans les lots sélectionnés" if lots else ""

# ------------------------------------------------------------------ indicateurs (courbes : un point par lot)
with st.container(horizontal=True):
    st.metric("Producteurs livreurs", fmt(len(controle)), border=True, chart_data=par_lot["Producteurs"].tolist(),
              help=f"{len(par_lot)} lot(s) · courbe : producteurs par lot")
    st.metric("Au registre", pct(len(au) / len(controle)) if len(controle) else "—", border=True,
              delta=f"{fmt(len(au))} sur {fmt(len(controle))}", delta_color="gray", delta_arrow="off",
              chart_data=(1 - par_lot["Part hors registre"].fillna(0)).tolist(),
              help="Part des producteurs livreurs présents dans le registre · courbe : part par lot")
    ui.indicateur_alerte("Hors registre", len(hors), grave=True,
                         ko=f"{fmt(len(avec_sugg))} avec suggestion",
                         help="Producteurs qui ont livré sans figurer dans le registre")
    ui.indicateur_alerte("Poids hors registre", int(poids_hors), valeur=f"{fmt(poids_hors)} kg", grave=True,
                         ko=f"{pct(poids_hors / poids_total)} du livré" if poids_total else "à vérifier",
                         help="Poids livré par des producteurs absents du registre")
    ui.indicateur_alerte("Planteurs sans livraison", len(sans), ok="tous ont livré",
                         ko=f"{pct(len(sans) / nb_reg)} du registre" if nb_reg else "à vérifier",
                         help="Planteurs du registre qui n'ont pas livré" + dans_lots)

# ------------------------------------------------------------------ verdict
if len(hors):
    st.error(f"**{fmt(len(hors))} producteur(s)** ont livré **{fmt(poids_hors)} kg** sans figurer dans le "
             + (f"registre ({pct(poids_hors / poids_total)} du poids livré). " if poids_total else "registre. ")
             + (f"Pour {fmt(len(avec_sugg))} d'entre eux, un code du registre est suggéré (plantation "
                "connue ou code très proche) : vérifiez la saisie."
                if len(avec_sugg) else
                "Aucun code proche n'existe dans le registre : ces producteurs sont à enregistrer "
                "(ou leurs livraisons à vérifier)."),
             title="Livreurs hors registre", icon=":material/person_off:")
    portee = f"{len(lots)} lot(s) sélectionné(s)" if lots else "tous les lots"
    st.download_button(
        f"Télécharger les {fmt(len(hors))} producteurs hors registre (Excel)",
        lambda: cas.exporter_hors_registre(reg, liv, f"{nom_source} — {portee}"),
        f"Hors_registre_{pd.Timestamp.today():%Y-%m-%d}.xlsx", mime=XLSX, type="primary",
        icon=":material/download:", on_click="ignore", key="cr_export_hors",
        help="Onglets : Résumé, Producteurs hors registre (un par ligne, poids, lots, dates) et "
             "Livraisons hors registre (toutes leurs lignes de livraison). Tient compte du filtre de lots.")
else:
    st.success(f"Les {fmt(len(controle))} producteurs qui ont livré sont tous dans le registre.",
               title="Aucun livreur hors registre", icon=":material/how_to_reg:")

if len(sans):
    st.info(f"**{fmt(len(sans))} planteur(s) du registre** sur {fmt(nb_reg)} ({pct(len(sans) / nb_reg)}) "
            f"n'ont pas livré{dans_lots} — estimation non livrée : "
            f"**{fmt(sans['Estimation (kg)'].sum())} kg**. Voir « Planteurs du registre sans livraison » "
            "plus bas.", icon=":material/person_cancel:")
else:
    st.info(f"Les {fmt(nb_reg)} planteurs du registre ont tous livré{dans_lots}.",
            icon=":material/groups:")

# ------------------------------------------------------------------ liste des producteurs
with st.container(key="carte-controle"):
    hb.entete_carte("Producteurs ayant livré", "Cliquez sur une ligne pour voir ses livraisons")
    with st.container(horizontal=True, vertical_alignment="bottom"):
        statut = st.segmented_control("Afficher", ["Hors registre", "Au registre", "Tous"],
                                      default="Hors registre" if len(hors) else "Tous", required=True,
                                      key="cr_statut")
        sugg = st.segmented_control("Suggestion", ["Toutes", "Avec suggestion", "Sans suggestion"],
                                    default="Toutes", required=True, key="cr_sugg",
                                    disabled=statut == "Au registre")
        recherche = st.text_input("Rechercher (code ou plantation)", placeholder="ex. SOCA-0929",
                                  key="cr_q")
        ui.bouton_reinitialiser(["cr_statut", "cr_sugg", "cr_q"], key="cr_reset")

    vue = controle
    if statut == "Hors registre":
        vue = vue[vue["Au registre"] == HORS_REGISTRE]
    elif statut == "Au registre":
        vue = vue[vue["Au registre"] == AU_REGISTRE]
    if statut != "Au registre" and sugg != "Toutes":
        avec = vue[SUGG] != ""
        vue = vue[avec if sugg == "Avec suggestion" else ~avec & (vue["Au registre"] == HORS_REGISTRE)]
    if recherche:
        vue = vue[vue["Farmer_ID"].str.contains(recherche, case=False, regex=False)
                  | vue["Plantations livrées"].str.contains(recherche, case=False, regex=False)
                  | vue[SUGG].str.contains(recherche, case=False, regex=False)]
    vue = vue.reset_index(drop=True)

    vides = [c for c in (SUGG, "Raison de la suggestion") if not vue[c].ne("").any()]
    choix = st.dataframe(
        vue.drop(columns=vides), hide_index=True, height=420, on_select="rerun", selection_mode="single-row",
        # une clé par jeu de filtres : la ligne sélectionnée ne passe pas à un autre producteur (ni hors
        # du tableau) quand les filtres changent
        key=f"cr_table_{hash((tuple(lots), statut, sugg, recherche, len(vue)))}",
        alt="Producteurs ayant livré et présence dans le registre",
        column_config={
            "Farmer_ID": st.column_config.TextColumn(pinned=True),
            "Au registre": st.column_config.TextColumn(pinned=True, width="small"),
            "Poids livré (kg)": st.column_config.NumberColumn(format="%.0f"),
            "Première livraison": st.column_config.DateColumn(format="DD/MM/YYYY"),
            "Dernière livraison": st.column_config.DateColumn(format="DD/MM/YYYY"),
        })
    with st.container(horizontal=True, vertical_alignment="center"):
        st.caption(f"{fmt(len(vue))} producteur(s) · {fmt(vue['Poids livré (kg)'].sum())} kg")
        st.download_button("Télécharger les producteurs affichés (Excel)", lambda: cas.exporter_controle_registre(vue),
                           "Controle_registre_livreurs.xlsx", mime=XLSX, icon=":material/download:",
                           on_click="ignore")

    lignes = [i for i in choix.selection.rows if i < len(vue)]
    if lignes:
        p = vue.iloc[lignes[0]]
        titre = f"Livraisons de {p['Farmer_ID']}"
        if p["Au registre"] == HORS_REGISTRE:
            titre += " — absent du registre"
            if p[SUGG]:
                titre += f" (suggestion : {p[SUGG]} {p['Nom au registre'] or ''}, {p['Raison de la suggestion']})"
        st.markdown(f"**{titre}**")
        st.dataframe(cas.livraisons_du_producteur(liv, p["Farmer_ID"]), hide_index=True,
                     alt=f"Lignes de livraison de {p['Farmer_ID']}", column_config={
                         "Date": st.column_config.DateColumn(format="DD/MM/YYYY"),
                         "Poids (kg)": st.column_config.NumberColumn(format="%.0f"),
                         "Sacs": st.column_config.NumberColumn(format="%d"),
                     })

# ------------------------------------------------------------------ registre sans livraison
with st.container(key="carte-sans-livraison"):
    hb.entete_carte("Planteurs du registre sans livraison",
                    f"{fmt(len(sans))} planteur(s) sur {fmt(nb_reg)} n'ont aucune livraison{dans_lots}")
    if sans.empty:
        st.success(f"Tous les planteurs du registre ont livré{dans_lots}.", icon=":material/how_to_reg:")
    else:
        with st.container(horizontal=True, vertical_alignment="bottom"):
            sections = st.multiselect("Section", sorted(sans["Section"].dropna().astype(str).unique()),
                                      placeholder="Toutes", key="sl_sections")
            q_sans = st.text_input("Rechercher (code ou nom)", placeholder="ex. ECA0001 ou KONAN",
                                   key="sl_q")
            ui.bouton_reinitialiser(["sl_sections", "sl_q"], key="sl_reset")
        vue_sans = sans
        if sections:
            vue_sans = vue_sans[vue_sans["Section"].astype(str).isin(sections)]
        if q_sans:
            vue_sans = vue_sans[vue_sans["Code planteur"].astype(str).str.contains(q_sans, case=False, regex=False)
                                | vue_sans["Nom"].astype(str).str.contains(q_sans, case=False, regex=False)]
        st.dataframe(vue_sans, hide_index=True, height=380, alt="Planteurs du registre sans livraison",
                     column_config={
                         "Code planteur": st.column_config.TextColumn(pinned=True),
                         "Surface (ha)": st.column_config.NumberColumn(format="%.2f"),
                         "Plantations": st.column_config.NumberColumn(format="%d"),
                         "Estimation (kg)": st.column_config.NumberColumn(format="%.0f"),
                     })
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption(f"{fmt(len(vue_sans))} planteur(s) · {fmt(vue_sans['Surface (ha)'].sum(), 2)} ha · "
                       f"{fmt(vue_sans['Estimation (kg)'].sum())} kg estimés")
            st.download_button("Télécharger les planteurs sans livraison (Excel)",
                               lambda: cas.exporter_sans_livraison(vue_sans),
                               f"Registre_sans_livraison_{pd.Timestamp.today():%Y-%m-%d}.xlsx", mime=XLSX,
                               icon=":material/download:", on_click="ignore", key="sl_export")

# ------------------------------------------------------------------ par lot
with st.container(key="carte-lots"):
    hb.entete_carte("Hors registre par lot d'export", "Poids livré par des producteurs absents du registre")
    if par_lot["Poids hors registre (kg)"].sum() > 0:
        st.bar_chart(par_lot, x="Lot", y="Poids hors registre (kg)", sort=False, color=ui.ROUGE,
                     y_label="Poids hors registre (kg)", alt="Poids livré hors registre par lot")
    st.dataframe(par_lot, hide_index=True, alt="Hors registre par lot", column_config={
        "Lot": st.column_config.TextColumn(),
        "Début": st.column_config.DateColumn(format="DD/MM/YYYY"),
        "Poids livré (kg)": st.column_config.NumberColumn(format="%.0f"),
        "Poids hors registre (kg)": st.column_config.NumberColumn(format="%.0f"),
        "Part hors registre": st.column_config.NumberColumn(format="percent"),
    })
