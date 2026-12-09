"""Page : registre des planteurs (feuille « Registre », tableau Par_planteur)."""

import pandas as pd
import streamlit as st

from traca.application import suivi as cas
from traca.presentation.streamlit.format import fmt
from traca.presentation.streamlit.source import choisir_source


@st.cache_data(show_spinner="Préparation du registre…", max_entries=10)
def preparer(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Colonnes de la feuille Registre + contrôles et livraisons."""
    return cas.registre_controle(reg, liv)


src = choisir_source(livraisons_requises=False)
df = preparer(src.reg, src.liv)

# ------------------------------------------------------------------ indicateurs
n = len(df)
with st.container(horizontal=True):
    st.metric("Planteurs", fmt(n), border=True)
    st.metric("Surface totale (ha)", fmt(df["Aire total (ha)"].sum(), 2), border=True)
    st.metric("Hommes / Femmes", f"{(df['Genre'] == 'M').sum()} / {(df['Genre'] == 'F').sum()}", border=True)
    st.metric("Sections", fmt(df["Section harmonisée"].replace("", pd.NA).nunique()), border=True,
              help=f"{df['Section'].nunique()} écritures différentes avant harmonisation.")
    est_max = df["Estimation  Maximum (Kg)"]
    st.metric("Estimation max (t)", fmt(est_max.sum() / 1000) if est_max.notna().any() else "-",
              border=True, help="Surface × rendement maximum (600 kg/ha). « - » si le registre "
                                "n'a pas de colonne « Estimation Maximum ».")
    st.metric("Estimation registre (t)", fmt(df["Estimation (Kg)"].sum() / 1000), border=True,
              help="Colonne « Estimation (Kg) » : surface × rendement moyen.")
    st.metric("Lignes à contrôler", fmt((df["Contrôle"] != "").sum()), border=True)

# ------------------------------------------------------------------ filtres
with st.container(horizontal=True, vertical_alignment="bottom"):
    sections = st.multiselect("Section (harmonisée)",
                              sorted(s for s in df["Section harmonisée"].unique() if s),
                              key="reg_sections", placeholder="Toutes")
    genre = st.segmented_control("Genre", ["M", "F"], selection_mode="multi", key="reg_genre")
    livraison = st.segmented_control("Livraisons", ["A livré", "N'a pas livré"], key="reg_livraison")
    controle = st.toggle("Seulement les lignes à contrôler", key="reg_controle")
    recherche = st.text_input("Rechercher (code ou nom)", key="reg_q", placeholder="ex. SOCA-0001")

vue = df
if sections:
    vue = vue[vue["Section harmonisée"].isin(sections)]
if genre:
    vue = vue[vue["Genre"].isin(genre)]
if livraison == "A livré":
    vue = vue[vue["Livré (kg)"] > 0]
elif livraison == "N'a pas livré":
    vue = vue[vue["Livré (kg)"] == 0]
if controle:
    vue = vue[vue["Contrôle"] != ""]
if recherche:
    vue = vue[vue["Code planteur"].str.contains(recherche, case=False, regex=False)
              | vue["Producteur"].fillna("").str.contains(recherche, case=False, regex=False)]

st.dataframe(vue, hide_index=True, height=520, alt="Registre des planteurs", column_config={
    "Code planteur": st.column_config.TextColumn(pinned=True),
    "Producteur": st.column_config.TextColumn(pinned=True),
    "production_est_max": st.column_config.NumberColumn(format="%.0f"),
    "Aire total (ha)": st.column_config.NumberColumn(format="%.4f"),
    "#plantations": st.column_config.NumberColumn(format="%d"),
    "Rendement moyen (kg/ha)": st.column_config.NumberColumn(format="%.0f"),
    "Estimation (Kg)": st.column_config.NumberColumn(format="%.0f"),
    "Rendement Maximum (Kg/Ha)": st.column_config.NumberColumn(format="%.0f"),
    "Estimation  Maximum (Kg)": st.column_config.NumberColumn(format="%.0f"),
    "Livré (kg)": st.column_config.NumberColumn(format="%.0f"),
})
with st.container(horizontal=True, vertical_alignment="center"):
    st.caption(f"{fmt(len(vue))} planteur(s) · {fmt(vue['Aire total (ha)'].sum(), 2)} ha · "
               f"{fmt(vue['Estimation  Maximum (Kg)'].sum())} kg d'estimation max")
    st.download_button("Télécharger (Excel)", lambda: cas.exporter_registre(vue), "Registre.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       icon=":material/download:", on_click="ignore")

# ------------------------------------------------------------------ répartition
st.subheader("Répartition par section")
par_section = (vue.groupby("Section harmonisée")
               .agg(Planteurs=("Code planteur", "count"), Surface_ha=("Aire total (ha)", "sum"),
                    Femmes=("Genre", lambda s: int((s == "F").sum())),
                    Estimation_max_kg=("Estimation  Maximum (Kg)", "sum"),
                    Écritures=("Section", lambda s: " | ".join(sorted(set(s.dropna().astype(str))))))
               .reset_index().rename(columns={"Section harmonisée": "Section"})
               .sort_values("Planteurs", ascending=False))
st.bar_chart(par_section.head(25), x="Section", y="Planteurs", horizontal=True, sort="-Planteurs",
             alt="Nombre de planteurs par section")
st.dataframe(par_section, hide_index=True, alt="Totaux du registre par section", column_config={
    "Surface_ha": st.column_config.NumberColumn("Surface (ha)", format="%.2f"),
    "Estimation_max_kg": st.column_config.NumberColumn("Estimation max (kg)", format="%.0f"),
    "Écritures": st.column_config.TextColumn("Écritures trouvées dans le registre", width="large"),
})
