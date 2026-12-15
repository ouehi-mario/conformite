"""Page : lignes de livraison (feuille « Livraison », tableau OCEAN), filtres et synthèses.
Le contrôle des livreurs par rapport au registre est sur la page « Contrôle registre »."""

import pandas as pd
import streamlit as st

from traca.application import suivi as cas
from traca.domaine.controle_registre import HORS_REGISTRE
from traca.presentation.streamlit.format import fmt
from traca.presentation.streamlit import ui
from traca.presentation.streamlit.source import Accueil, choisir_source


@st.cache_data(show_spinner="Préparation des livraisons…", max_entries=10)
def preparer(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Colonnes de la feuille Livraison + contrôles ligne par ligne."""
    return cas.livraisons_controlees(reg, liv)


ui.intro("Lignes des fichiers de livraison (tableau OCEAN) : filtres par lot, exportateur et période, contrôles ligne par ligne et synthèses par lot, par jour ou par fichier.")

src = choisir_source(registre_requis=False, accueil=Accueil("Livraisons", [
    "toutes les lignes de livraison, avec des filtres par lot, exportateur, période et planteur ;",
    "les contrôles ligne par ligne : hors registre, Farm_ID incohérent, doublons, poids nul ou illisible ;",
    "les synthèses par lot, par jour et par fichier, à télécharger en Excel."]))
df = preparer(src.reg, src.liv)
registre_charge = len(src.reg) > 0

# ------------------------------------------------------------------ indicateurs
dmin, dmax = df["Date of purchase from cooperative"].min(), df["Date of purchase from cooperative"].max()
with st.container(horizontal=True):
    st.metric("Lignes de livraison", fmt(len(df)), border=True)
    st.metric("Poids net livré (t)", fmt(df["Net Weight (KG)"].sum() / 1000, 1), border=True)
    st.metric("Producteurs livreurs", fmt(df["Farmer_ID"].nunique()), border=True)
    st.metric("Lots d'export", fmt(df["Lot"].nunique()), border=True)
    st.metric("Période", f"{dmin:%d/%m/%y} → {dmax:%d/%m/%y}" if pd.notna(dmin) else "—", border=True)
    ui.indicateur_alerte("Lignes à contrôler", int((df["Contrôle"] != "").sum()), ok="aucune",
                         help="Choisissez un « Contrôle » dans les filtres ci-dessous pour les afficher.")

if registre_charge:
    hors = df[df["Au registre"] == HORS_REGISTRE]
    if len(hors):
        st.warning(f"{fmt(hors['Farmer_ID'].nunique())} producteur(s) ont livré sans être dans le registre "
                   f"({fmt(hors['Net Weight (KG)'].sum())} kg). Contrôle « Hors registre » ci-dessous, détail et "
                   "export sur la page « Contrôle registre ».", icon=":material/person_off:")
    else:
        st.success("Tous les producteurs qui ont livré sont dans le registre.", icon=":material/how_to_reg:")
    st.page_link("traca/presentation/streamlit/pages/controle_registre.py", label="Ouvrir le contrôle registre",
                 icon=":material/person_search:")
else:
    st.info("Chargez un registre (Source des données) pour savoir si chaque producteur livreur y figure.",
            icon=":material/person_search:")

# ------------------------------------------------------------------ filtres
lots_tries = (df.groupby("Lot")["Date of purchase from cooperative"].min().sort_values().index.tolist())
with ui.carte("lignes", "Lignes de livraison", "Une ligne par livraison · « Contrôle » : anomalies de la ligne"):
    with st.container(horizontal=True, vertical_alignment="bottom"):
        lots = st.multiselect("Lot d'export", lots_tries, key="liv_lots", placeholder="Tous")
        exportateurs = st.multiselect("Exportateur", sorted(df["Exporter"].dropna().astype(str).unique()),
                                      key="liv_exp", placeholder="Tous")
        if pd.notna(dmin):
            periode = st.date_input("Période d'achat", (dmin.date(), dmax.date()), min_value=dmin.date(),
                                    max_value=dmax.date(), format="DD/MM/YYYY", key="liv_periode")
        else:
            periode = ()
        recherche = st.text_input("Rechercher (Farmer_ID ou Farm_ID)", key="liv_q", placeholder="ex. SOCA-0929")
        ui.bouton_reinitialiser(["liv_lots", "liv_exp", "liv_periode", "liv_q", "liv_ctrl"], key="liv_reset")
    types_ctrl = (["Hors registre"] if registre_charge else []) + [
        "Farm_ID ≠ planteur", "Code corrigé", "Farmer_ID vide", "Doublon exact", "Poids nul", "Poids illisible"]
    ctrl = st.pills("Contrôles", types_ctrl, selection_mode="multi", key="liv_ctrl")

    vue = df
    if lots:
        vue = vue[vue["Lot"].isin(lots)]
    if exportateurs:
        vue = vue[vue["Exporter"].astype(str).isin(exportateurs)]
    if isinstance(periode, (tuple, list)) and len(periode) == 2:
        d0, d1 = (pd.Timestamp(p) for p in periode)
        vue = vue[vue["Date of purchase from cooperative"].between(d0, d1 + pd.Timedelta(days=1) - pd.Timedelta(seconds=1))]
    if recherche:
        vue = vue[vue["Farmer_ID"].str.contains(recherche, case=False, regex=False)
                  | vue["Farm_ID"].str.contains(recherche, case=False, regex=False)]
    ctrl = [t for t in ctrl if t in types_ctrl]  # « Hors registre » choisi puis registre retiré : ignoré
    if ctrl:
        vue = vue[vue["Contrôle"].apply(lambda c: any(t in c for t in ctrl))]

    st.dataframe(vue.drop(columns=["Lot"]), hide_index=True, height=520, alt="Lignes de livraison", column_config={
        "Export lot N°/Connaissement": st.column_config.TextColumn(),
        "Date of purchase from cooperative": st.column_config.DateColumn(format="DD/MM/YYYY"),
        "Net Weight (KG)": st.column_config.NumberColumn(format="%.0f"),
        "Nb Sacs": st.column_config.NumberColumn(format="%d"),
        "Farmer_ID": st.column_config.TextColumn(pinned=True),
    })
    with st.container(horizontal=True, vertical_alignment="center"):
        st.caption(f"{fmt(len(vue))} ligne(s) · {fmt(vue['Net Weight (KG)'].sum())} kg · "
                   f"{fmt(vue['Farmer_ID'].nunique())} producteur(s) · {vue['Lot'].nunique()} lot(s)")
        st.download_button("Télécharger les lignes affichées (Excel)", lambda: cas.exporter_livraisons(vue),
                           "Livraison.xlsx", key="liv_export",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           icon=":material/download:", on_click="ignore")


# ------------------------------------------------------------------ synthèses
with ui.carte("syntheses", "Synthèses", "Lignes affichées ci-dessus, regroupées"):
    graph = st.segmented_control("Synthèse", ["Par lot", "Par jour", "Par fichier"], default="Par lot",
                                 required=True, key="liv_graph")
    if graph == "Par lot":
        s = (vue.groupby("Lot")
             .agg(Début=("Date of purchase from cooperative", "min"), Fin=("Date of purchase from cooperative", "max"),
                  Exportateur=("Exporter", lambda x: ", ".join(sorted(set(x.dropna().astype(str))))),
                  Lignes=("Net Weight (KG)", "size"), Producteurs=("Farmer_ID", "nunique"),
                  Poids_kg=("Net Weight (KG)", "sum"), Sacs=("Nb Sacs", "sum"))
             .reset_index().sort_values("Début"))
        st.bar_chart(s, x="Lot", y="Poids_kg", sort=False, y_label="Poids net (kg)",
                     alt="Poids net livré par lot d'export")
        st.dataframe(s, hide_index=True, alt="Synthèse par lot", column_config={
            "Début": st.column_config.DateColumn(format="DD/MM/YYYY"),
            "Fin": st.column_config.DateColumn(format="DD/MM/YYYY"),
            "Poids_kg": st.column_config.NumberColumn("Poids net (kg)", format="%.0f"),
        })
    elif graph == "Par jour":
        s = (vue.dropna(subset=["Date of purchase from cooperative"])
             .groupby(vue["Date of purchase from cooperative"].dt.normalize())
             .agg(Poids_kg=("Net Weight (KG)", "sum"), Lignes=("Net Weight (KG)", "size"))
             .reset_index().rename(columns={"Date of purchase from cooperative": "Date"}))
        st.bar_chart(s, x="Date", y="Poids_kg", y_label="Poids net (kg)", alt="Poids net livré par jour")
    else:
        s = (vue.groupby("Source.Name", dropna=False)
             .agg(Lots=("Lot", lambda x: ", ".join(sorted(set(x)))), Lignes=("Net Weight (KG)", "size"),
                  Poids_kg=("Net Weight (KG)", "sum"))
             .reset_index().rename(columns={"Source.Name": "Fichier"}))
        st.dataframe(s, hide_index=True, alt="Synthèse par fichier source", column_config={
            "Poids_kg": st.column_config.NumberColumn("Poids net (kg)", format="%.0f"),
        })
