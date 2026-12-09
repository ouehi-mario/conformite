"""Page : livraisons (feuille « Livraison », tableau OCEAN)."""

import pandas as pd
import streamlit as st

from traca.application import suivi as cas
from traca.domaine.controle_registre import AU_REGISTRE, HORS_REGISTRE
from traca.presentation.streamlit.format import fmt
from traca.presentation.streamlit.source import choisir_source


@st.cache_data(show_spinner="Préparation des livraisons…", max_entries=10)
def preparer(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Colonnes de la feuille Livraison + contrôles ligne par ligne."""
    return cas.livraisons_controlees(reg, liv)


@st.cache_data(show_spinner=False, max_entries=10)
def verifier(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    return cas.controler_livreurs(reg, liv)


src = choisir_source(registre_requis=False)
df = preparer(src.reg, src.liv)
controle_reg = verifier(src.reg, src.liv)
registre_charge = len(src.reg) > 0

# ------------------------------------------------------------------ indicateurs
dmin, dmax = df["Date of purchase from cooperative"].min(), df["Date of purchase from cooperative"].max()
with st.container(horizontal=True):
    st.metric("Lignes de livraison", fmt(len(df)), border=True)
    st.metric("Poids net livré (t)", fmt(df["Net Weight (KG)"].sum() / 1000, 1), border=True)
    st.metric("Producteurs livreurs", fmt(df["Farmer_ID"].nunique()), border=True)
    st.metric("Lots d'export", fmt(df["Lot"].nunique()), border=True)
    st.metric("Période", f"{dmin:%d/%m/%y} → {dmax:%d/%m/%y}" if pd.notna(dmin) else "-", border=True)
    st.metric("Lignes à contrôler", fmt((df["Contrôle"] != "").sum()), border=True)

if registre_charge:
    hors = controle_reg[controle_reg["Au registre"] == HORS_REGISTRE]
    with st.container(horizontal=True):
        st.metric("Livreurs au registre", fmt((controle_reg["Au registre"] == AU_REGISTRE).sum()), border=True)
        st.metric("Livreurs HORS registre", fmt(len(hors)), border=True)
        st.metric("Poids livré hors registre (kg)", fmt(hors["Poids livré (kg)"].sum()), border=True)
    if len(hors):
        st.warning(f"{len(hors)} producteur(s) ont livré sans être dans le registre "
                   f"({fmt(hors['Poids livré (kg)'].sum())} kg). Détail : synthèse « Contrôle registre » "
                   "ci-dessous, ou filtre « Registre » = « Hors registre ».", icon=":material/person_off:")
    else:
        st.success("Tous les producteurs qui ont livré sont dans le registre.", icon=":material/how_to_reg:")
else:
    st.info("Chargez un registre (Source des données) pour savoir si chaque producteur livreur y figure.",
            icon=":material/person_search:")

# ------------------------------------------------------------------ filtres
lots_tries = (df.groupby("Lot")["Date of purchase from cooperative"].min().sort_values().index.tolist())
with st.container(horizontal=True, vertical_alignment="bottom"):
    lots = st.multiselect("Lot d'export", lots_tries, key="liv_lots", placeholder="Tous")
    exportateurs = st.multiselect("Exportateur", sorted(df["Exporter"].dropna().astype(str).unique()),
                                  key="liv_exp", placeholder="Tous")
    if pd.notna(dmin):
        periode = st.date_input("Période d'achat", (dmin.date(), dmax.date()), min_value=dmin.date(),
                                max_value=dmax.date(), format="DD/MM/YYYY", key="liv_periode")
    else:
        periode = ()
    recherche = st.text_input("Planteur (Farmer_ID ou Farm_ID)", key="liv_q", placeholder="ex. SOCA-0929")
    filtre_reg = st.segmented_control("Registre", ["Tous", "Au registre", "Hors registre"], default="Tous",
                                      required=True, key="liv_reg", disabled=not registre_charge)
types_ctrl = ["Hors registre", "Farm_ID ≠ planteur", "Code corrigé", "Farmer_ID vide", "Doublon exact",
              "Poids nul"]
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
if ctrl:
    vue = vue[vue["Contrôle"].apply(lambda c: any(t in c for t in ctrl))]
if filtre_reg == "Au registre":
    vue = vue[vue["Au registre"] == AU_REGISTRE]
elif filtre_reg == "Hors registre":
    vue = vue[vue["Au registre"] == HORS_REGISTRE]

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
    st.download_button("Télécharger (Excel)", lambda: cas.exporter_livraisons(vue), "Livraison.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       icon=":material/download:", on_click="ignore")

# ------------------------------------------------------------------ synthèses
graph = st.segmented_control("Synthèse", ["Contrôle registre", "Par lot", "Par jour", "Par fichier"],
                             default="Contrôle registre", required=True, key="liv_graph")
if graph == "Contrôle registre":
    st.caption("Une ligne par producteur ayant livré : présent ou non dans le registre chargé. "
               "Les producteurs hors registre sont en tête. Une suggestion est proposée quand la "
               "plantation livrée appartient à un planteur du registre.")
    cr = controle_reg
    if filtre_reg == "Au registre":
        cr = cr[cr["Au registre"] == AU_REGISTRE]
    elif filtre_reg == "Hors registre":
        cr = cr[cr["Au registre"] == HORS_REGISTRE]
    if recherche:
        cr = cr[cr["Farmer_ID"].str.contains(recherche, case=False, regex=False)
                | cr["Plantations livrées"].str.contains(recherche, case=False, regex=False)]
    cols_vides = [c for c in ("Code registre suggéré", "Raison de la suggestion") if not cr[c].ne("").any()]
    st.dataframe(cr.drop(columns=cols_vides), hide_index=True, alt="Contrôle des livreurs par rapport au registre",
                 column_config={
                     "Farmer_ID": st.column_config.TextColumn(pinned=True),
                     "Au registre": st.column_config.TextColumn(pinned=True, width="small"),
                     "Poids livré (kg)": st.column_config.NumberColumn(format="%.0f"),
                     "Première livraison": st.column_config.DateColumn(format="DD/MM/YYYY"),
                     "Dernière livraison": st.column_config.DateColumn(format="DD/MM/YYYY"),
                 })
    st.download_button("Télécharger le contrôle registre (Excel)", lambda: cas.exporter_controle_registre(cr),
                       "Controle_registre_livreurs.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       icon=":material/download:", on_click="ignore")
elif graph == "Par lot":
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
