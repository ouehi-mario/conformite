"""Page : suivi des livraisons OceanTrace (registre ↔ livraisons)."""

from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from traca.application import suivi as cas
from traca.domaine import suivi as ds
from traca.presentation.streamlit import habillage as hb
from traca.presentation.streamlit.format import fmt
from traca.presentation.streamlit.source import choisir_source


COULEURS_STATUTS = {
    ds.STATUT_OK: hb.VIOLET, ds.STATUT_DEPASSEMENT: hb.ORANGE, ds.STATUT_AU_DELA: "#F7704F",
    ds.STATUT_AUCUNE: hb.ROSE, ds.STATUT_INCOH: hb.BLEU, ds.STATUT_HORS: hb.MARINE,
}


def courbe_livraisons(liv: pd.DataFrame, hors_ids: set) -> alt.Chart:
    """Aires lissées par semaine : livré au registre / hors registre (comme la courbe du modèle)."""
    d = liv.dropna(subset=["date"]).assign(
        Série=lambda x: x["farmer_id"].isin(hors_ids).map({True: "Hors registre", False: "Au registre"}))
    d = (d.groupby([pd.Grouper(key="date", freq="W"), "Série"])["poids"].sum().div(1000)
         .rename("Livré (t)").reset_index().rename(columns={"date": "Semaine"}))
    couleurs = alt.Scale(domain=["Au registre", "Hors registre"], range=[hb.ROSE, hb.VIOLET])
    base = alt.Chart(d).encode(
        x=alt.X("Semaine:T", title=None, axis=alt.Axis(format="%d/%m", grid=False, labelColor="#9A9EB5")),
        y=alt.Y("Livré (t):Q", title=None, axis=alt.Axis(gridColor="#F0F1F6", labelColor="#9A9EB5")),
        color=alt.Color("Série:N", scale=couleurs, legend=alt.Legend(orient="top", title=None)),
        tooltip=[alt.Tooltip("Semaine:T", format="%d/%m/%Y"), "Série:N", alt.Tooltip("Livré (t):Q", format=".1f")])
    aire = base.mark_area(interpolate="monotone", opacity=0.18)
    ligne = base.mark_line(interpolate="monotone", strokeWidth=2.5)
    return (aire + ligne).properties(height=230, background="#FFFFFF").configure_view(stroke=None)


def anneau_statuts(planteurs: pd.DataFrame) -> alt.Chart:
    d = planteurs["Statut"].value_counts().rename_axis("Statut").reset_index(name="Planteurs")
    return (alt.Chart(d).mark_arc(innerRadius=62, outerRadius=92, stroke="#FFFFFF", strokeWidth=2)
            .encode(theta="Planteurs:Q",
                    color=alt.Color("Statut:N", scale=alt.Scale(domain=list(COULEURS_STATUTS),
                                                                range=list(COULEURS_STATUTS.values())),
                                    legend=None),
                    tooltip=["Statut:N", "Planteurs:Q"])
            .properties(height=210, background="#FFFFFF").configure_view(stroke=None))


def activites_recentes(lots: pd.DataFrame) -> list[dict]:
    couleurs = [(hb.ROSE, "camion"), (hb.VIOLET, "eclair"), (hb.BLEU, "coche"),
                (hb.ORANGE, "eclair"), (hb.VERT, "coche")]
    recents = lots.dropna(subset=["Fin"]).sort_values("Fin", ascending=False).head(5)
    evts = []
    for (_, l), (c, g) in zip(recents.iterrows(), couleurs):
        evts.append({"quand": f"{l['Fin']:%d/%m/%y}", "titre": f"Lot {l['Lot']} chargé",
                     "qui": f"{fmt(l['Poids_kg'])} kg",
                     "quoi": f"· {int(l['Producteurs'])} producteurs" + (f" · {l['Exportateur']}" if l["Exportateur"] else ""),
                     "couleur": c, "glyphe": g})
    return evts


def colorer_statut(v: str) -> str:
    c = COULEURS_STATUTS.get(v)
    return f"background-color: {c}; color: #FFFFFF; font-weight: 500" if c else ""


@st.cache_data(show_spinner="Calcul du suivi…", max_entries=20)
def calculer(reg: pd.DataFrame, liv: pd.DataFrame, base: str, seuil: float, dedupe: bool):
    return cas.calculer_suivi(reg, liv, base, seuil, dedupe)


# ------------------------------------------------------------------ paramètres
with st.sidebar:
    st.header("Paramètres", divider="gray")
    base_label = st.segmented_control(
        "Estimation de référence",
        ["Maximum (600 kg/ha)", "Registre (rendement moyen)"],
        default="Maximum (600 kg/ha)", required=True, key="base",
        help="Maximum = surface × rendement plafond (colonne « Estimation Maximum »). "
             "Registre = colonne « Estimation (Kg) », basée sur le rendement moyen.")
    seuil = st.slider("Seuil de dépassement", 0.5, 1.0, 0.70, 0.05, format="percent", key="seuil")
    dedupe = st.toggle("Ignorer les livraisons en double exact", value=False, key="dedupe")

base = ds.BASE_MAX if base_label.startswith("Maximum") else ds.BASE_REGISTRE

src = choisir_source()
reg, liv, source = src.reg, src.liv, src.nom

res, excel = calculer(reg, liv, base, seuil, dedupe)
k = res["kpis"]
planteurs: pd.DataFrame = res["planteurs"]

periode = (f"du {k['date_min']:%d/%m/%Y} au {k['date_max']:%d/%m/%Y}"
           if pd.notna(k["date_min"]) else "")
periode_courte = (f"{k['date_min']:%d/%m/%y} – {k['date_max']:%d/%m/%y}"
                  if pd.notna(k["date_min"]) else "")
hors_ids = set(planteurs.loc[planteurs["Statut"] == ds.STATUT_HORS, "Code planteur"])
nb_reg = max(int(k["planteurs_registre"]), 1)

# ------------------------------------------------------------------ rangée 1 : tableau de bord + anneau
haut_g, haut_d = st.columns([2.15, 1], gap="medium")
with haut_g.container(key="carte-tableau"):
    hb.entete_carte("Tableau de bord", f"Aperçu des livraisons {periode}".strip())
    g1, g2 = st.columns([1, 2.6], gap="medium")
    with g1:
        st.html(f"""
<div style="margin-top:0.8rem">
  <div style="font-size:1.6rem;font-weight:600;color:#3A3F63">{fmt(k['livre_t'], 1)} t</div>
  <div style="font-size:0.75rem;color:#9A9EB5;margin-bottom:1.1rem">Volume livré sur la période</div>
  <div style="font-size:1.6rem;font-weight:600;color:#3A3F63">{fmt(k['livreurs_registre'])}</div>
  <div style="font-size:0.75rem;color:#9A9EB5;margin-bottom:1.1rem">Planteurs du registre ayant livré</div>
</div>""")
        st.download_button("Télécharger le suivi", excel,
                           f"Suivi_{Path(source.split(' + ')[0]).stem}.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           icon=":material/download:", type="primary", on_click="ignore")
    with g2:
        st.altair_chart(courbe_livraisons(liv, hors_ids), width="stretch")
    hb.mini_stats([
        (hb.ROSE, "groupe", "Planteurs au registre", fmt(k["planteurs_registre"])),
        (hb.VIOLET, "boite", "Volume attendu", f"{fmt(k['estimation_t'])} t"),
        (hb.BLEU, "liste", "Sans livraison", fmt(k["sans_livraison"])),
        (hb.ORANGE, "alerte", "Anomalies", fmt(len(res["anomalies"]))),
    ])

with haut_d.container(key="carte-anneau"):
    hb.entete_carte("Statuts des planteurs", f"{fmt(len(planteurs))} planteurs suivis")
    st.altair_chart(anneau_statuts(planteurs), width="stretch")
    hb.pourcentages([
        (hb.ROSE, k["livreurs_registre"] / nb_reg, "Ont livré"),
        (hb.VIOLET, k["depassement"] / nb_reg, f"≥ {seuil:.0%}"),
        (hb.ORANGE, k["sans_livraison"] / nb_reg, "Sans livraison"),
    ])

# ------------------------------------------------------------------ rangée 2 : cartes en dégradé
lots_tri = res["lots"].sort_values("Début")
daily = res["daily"]
nb_jour = liv.dropna(subset=["date"]).groupby(liv["date"].dt.normalize()).size()
hb.cartes_degradees(
    rose={"libelle": "Volume livré", "valeur": f"{fmt(k['livre_t'], 1)} t",
          "detail": periode_courte, "serie": lots_tri["Poids_kg"].tolist()},
    violet={"libelle": "Taux de livraison global",
            "valeur": f"{k['taux_global']:.1%}" if k["taux_global"] else "-",
            "detail": f"{fmt(k['livre_t'])} t livrées sur {fmt(k['estimation_t'])} t attendues",
            "serie": daily["Poids livré (kg)"].rolling(5, min_periods=1).mean().tolist()},
    bleu={"libelle": "Livraisons", "valeur": fmt(k["lignes"]),
          "detail": f"{k['lots']} lots", "serie": nb_jour.tolist()},
    orange={"libelle": "Hors registre", "valeur": f"{fmt(k['poids_hors_registre'])} kg",
            "detail": f"{k['hors_registre']} producteur(s)", "serie": lots_tri["Hors_registre_kg"].tolist()},
)

if k["hors_registre"] or k["doublons"] or k["sans_code_lignes"] or k["codes_rapproches"]:
    st.warning(f"{k['hors_registre']} producteur(s) hors registre ({fmt(k['poids_hors_registre'])} kg), "
               f"{k['doublons']} ligne(s) de livraison en double exact, "
               f"{k['sans_code_lignes']} ligne(s) sans code planteur (non comptées) et "
               f"{k['codes_rapproches']} code(s) écrit(s) autrement que dans le registre (rapprochés). "
               "Voir la vue « Anomalies ».", title="Points à vérifier")

# ------------------------------------------------------------------ activités + vues détaillées
bas_g, bas_d = st.columns([1, 2.2], gap="medium")
with bas_g.container(key="carte-activites"):
    hb.entete_carte("Activités récentes", "Derniers lots d'export chargés")
    hb.frise(activites_recentes(res["lots"]))

with bas_d.container(key="carte-vues"):
    hb.entete_carte("Statut des planteurs", "Détail par planteur, lot, section et anomalie")
    vue = st.segmented_control("Vue", ["Planteurs", "Lots", "Évolution", "Sections", "Anomalies"],
                               default="Planteurs", required=True, label_visibility="collapsed", key="vue")

    if vue == "Planteurs":
        with st.container(horizontal=True, vertical_alignment="bottom"):
            statuts = st.multiselect("Statut", ds.STATUTS, key="f_statut", placeholder="Tous")
            sections = st.multiselect("Section", sorted(planteurs["Section"].dropna().unique()),
                                      key="f_section", placeholder="Toutes")
            recherche = st.text_input("Rechercher (code ou nom)", key="f_recherche",
                                      placeholder="ex. SOCA-0929")
        df = planteurs
        if statuts:
            df = df[df["Statut"].isin(statuts)]
        if sections:
            df = df[df["Section"].isin(sections)]
        if recherche:
            m = (df["Code planteur"].str.contains(recherche, case=False, regex=False)
                 | df["Nom"].fillna("").str.contains(recherche, case=False, regex=False))
            df = df[m]
        st.dataframe(df.style.map(colorer_statut, subset=["Statut"]), hide_index=True,
                     alt="Suivi des livraisons par planteur", column_config={
            "Surface (ha)": st.column_config.NumberColumn(format="%.4f"),
            "Estimation (kg)": st.column_config.NumberColumn(format="%.0f"),
            "Livré (kg)": st.column_config.NumberColumn(format="%.0f"),
            "Reste à livrer (kg)": st.column_config.NumberColumn(format="%.0f"),
            "Taux de livraison": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1.4),
            "Première livraison": st.column_config.DateColumn(format="DD/MM/YYYY"),
            "Dernière livraison": st.column_config.DateColumn(format="DD/MM/YYYY"),
        })
        st.caption(f"{len(df)} planteur(s) · {fmt(df['Livré (kg)'].sum())} kg livrés")

    elif vue == "Lots":
        lots = res["lots"]
        st.bar_chart(lots, x="Lot", y="Poids_kg", x_label="Lot", y_label="Poids livré (kg)", sort=False,
                     alt="Poids livré par lot d'export")
        st.dataframe(lots, hide_index=True, alt="Détail des lots d'export", column_config={
            "Début": st.column_config.DateColumn(format="DD/MM/YYYY"),
            "Fin": st.column_config.DateColumn(format="DD/MM/YYYY"),
            "Poids_kg": st.column_config.NumberColumn("Poids (kg)", format="%.0f"),
            "Hors_registre_kg": st.column_config.NumberColumn("Dont hors registre (kg)", format="%.0f"),
        })

    elif vue == "Évolution":
        daily = res["daily"]
        st.line_chart(daily, x="Date", y="Cumul (t)", y_label="Livré cumulé (t)",
                      alt="Volume livré cumulé dans le temps")
        st.bar_chart(daily, x="Date", y="Poids livré (kg)", alt="Poids livré par jour")

    elif vue == "Sections":
        secs = res["sections"]
        st.bar_chart(secs.head(25), x="Section", y="Livré_kg", horizontal=True, sort="-Livré_kg",
                     x_label="Livré (kg)", y_label="Section", alt="Volume livré par section")
        st.caption("Les sections sont harmonisées (accents, ponctuation, espaces). "
                   "Les orthographes proches à vérifier sont listées dans « Anomalies ».")
        st.dataframe(secs, hide_index=True, alt="Totaux par section", column_config={
            "Surface_ha": st.column_config.NumberColumn("Surface (ha)", format="%.2f"),
            "Estimation_kg": st.column_config.NumberColumn("Estimation (kg)", format="%.0f"),
            "Livré_kg": st.column_config.NumberColumn("Livré (kg)", format="%.0f"),
            "Taux": st.column_config.ProgressColumn("Taux", format="percent", min_value=0, max_value=1.2),
        })

    else:
        an = res["anomalies"]
        if an.empty:
            st.success("Aucune anomalie détectée.")
        else:
            types = st.pills("Type d'anomalie", sorted(an["Type"].unique()), selection_mode="multi",
                             key="f_types")
            vue_an = an[an["Type"].isin(types)] if types else an
            st.dataframe(vue_an, hide_index=True, alt="Liste des anomalies",
                         column_config={"Poids (kg)": st.column_config.NumberColumn(format="%.0f")})
            st.caption(f"{len(vue_an)} anomalie(s) affichée(s)")
