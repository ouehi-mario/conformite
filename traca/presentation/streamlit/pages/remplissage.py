"""Page : remplit « par planteur » à partir de « par plantation »."""

from pathlib import Path

import streamlit as st

from traca.application import remplissage as cas

RULES = {
    "Dominante (plus grande surface)": cas.RULE_DOMINANT,
    "FT/RA si au moins une": cas.RULE_RA,
    "Toutes (A / B)": cas.RULE_ALL,
}


@st.cache_data(show_spinner="Traitement du fichier…", max_entries=10)
def run(data: bytes, section_rule: str, cert_rule: str):
    return cas.remplir_pour_affichage(data, section_rule, cert_rule)


st.caption("Regroupe les plantations de la feuille « par plantation » par code producteur "
           "et remplit la feuille « par planteur ». Le fichier d'origine n'est pas modifié.")

# ----------------------------------------------------------------- entrée
with st.container(border=True):
    uploaded = st.file_uploader("Fichier Excel", type=["xlsx", "xlsm"])
    local = cas.registres_a_remplir()
    if uploaded is not None:
        file_name, file_bytes = uploaded.name, uploaded.getvalue()
    elif local:
        choice = st.selectbox("Ou choisir un fichier du dossier", local, format_func=lambda p: p.name)
        file_name, file_bytes = choice.name, choice.read_bytes()
    else:
        st.info("Importez un fichier Excel contenant les feuilles « par plantation » et « par planteur » "
                "(ou « Per farm » et « Per farmer »).")
        st.stop()

    with st.container(horizontal=True):
        sec_label = st.segmented_control("Section si plusieurs valeurs",
                                         ["Dominante (plus grande surface)", "Toutes (A / B)"],
                                         default="Dominante (plus grande surface)", required=True,
                                         key="regle_section")
        cert_label = st.segmented_control("Certification si plusieurs valeurs", list(RULES),
                                          default="Dominante (plus grande surface)", required=True,
                                          key="regle_certif")

try:
    out_bytes, planteurs, anomalies, nb_plantations, colonnes = run(file_bytes, RULES[sec_label],
                                                                    RULES[cert_label])
except Exception as exc:  # noqa: BLE001
    st.error(str(exc), title="Impossible de traiter le fichier")
    st.stop()

# ----------------------------------------------------------------- résultats
area_col, est_col = "Total Area (Ha)", "Estimation (kg)"
code_col, nom_col = colonnes["code"], colonnes["nom"]  # « farmer id » / « Farmer Code »…
with st.container(horizontal=True):
    st.metric("Planteurs", f"{len(planteurs):,}".replace(",", " "), border=True)
    st.metric("Plantations", f"{nb_plantations:,}".replace(",", " "), border=True)
    st.metric("Surface totale (ha)", f"{planteurs[area_col].sum():,.2f}".replace(",", " "),
              border=True)
    st.metric("Estimation totale (kg)", f"{planteurs[est_col].sum():,.0f}".replace(",", " "),
              border=True)
    st.metric("Anomalies", len(anomalies), border=True)

base = Path(file_name).stem
st.download_button("Télécharger le fichier rempli", out_bytes, f"{base} - rempli.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                   icon=":material/download:", type="primary", width="stretch", on_click="ignore")

view = st.segmented_control("Vue", ["Par planteur", "Anomalies", "Par section"],
                            default="Par planteur", required=True, label_visibility="collapsed",
                            key="r_vue")

if view == "Par planteur":
    search = st.text_input("Rechercher (code ou nom)", placeholder="ex. YEYAFT4518 ou KOUASSI",
                           key="r_recherche")
    df = planteurs
    if search:
        mask = df[code_col].astype(str).str.contains(search, case=False, regex=False)
        if nom_col:
            mask |= df[nom_col].astype(str).str.contains(search, case=False, regex=False)
        df = df[mask]
    st.dataframe(df, hide_index=True, alt="Feuille par planteur remplie",
                 column_config={
                     area_col: st.column_config.NumberColumn(format="%.4f"),
                     est_col: st.column_config.NumberColumn(format="%.2f"),
                 })
    st.caption(f"{len(df)} ligne(s) affichée(s)")

elif view == "Anomalies":
    if anomalies.empty:
        st.success("Aucune anomalie détectée.")
    else:
        st.warning("Ces points sont aussi listés dans la feuille « Anomalies » du fichier téléchargé.",
                   title=f"{len(anomalies)} anomalie(s) à vérifier")
        st.dataframe(anomalies, hide_index=True, alt="Liste des anomalies")

else:
    sec_col = next(c for c in planteurs.columns if c.lower().startswith("section"))
    by_section = (planteurs.groupby(sec_col)
                  .agg(Planteurs=(code_col, "count"), Surface_ha=(area_col, "sum"),
                       Estimation_kg=(est_col, "sum"))
                  .sort_values("Surface_ha", ascending=False)
                  .reset_index())
    st.bar_chart(by_section, x=sec_col, y="Surface_ha", horizontal=True,
                 x_label="Surface (ha)", y_label="Section", sort="-Surface_ha",
                 alt="Surface totale par section")
    st.dataframe(by_section, hide_index=True, alt="Totaux par section",
                 column_config={"Surface_ha": st.column_config.NumberColumn("Surface (ha)", format="%.2f"),
                                "Estimation_kg": st.column_config.NumberColumn("Estimation (kg)", format="%.0f")})
