"""Page : compléter un registre OCEAN selon la référence (REFERENCE_REGISTRE_OCEAN.xlsx).

Pour chaque colonne de la référence : présente dans le registre → inchangée ; absente → ajoutée et
remplie (règles : traca.domaine.completion). Le registre chargé n'est jamais modifié."""

from pathlib import Path

import pandas as pd
import streamlit as st

from traca.application import completion as cas
from traca.application.conformite import FICHIERS_DEFAUT, FICHIERS_DU_POSTE
from traca.domaine.entetes import canon
from traca.infrastructure import fichiers
from traca.presentation.streamlit import habillage as hb
from traca.presentation.streamlit.feuilles import XLSX, choisir_fichier, pour_affichage
from traca.presentation.streamlit.format import fmt

# Registre proposé par défaut : le fichier propre (page Conformité), s'il a été exporté dans le projet.
REGISTRE_DEFAUT = next((p for p in (fichiers.RACINE / f"{FICHIERS_DEFAUT['OCEAN'].stem} - {n}.xlsx"
                                    for n in ("propre RA FT", "sans absents RA FT")) if p.exists()),
                       fichiers.RACINE / f"{FICHIERS_DEFAUT['OCEAN'].stem} - sans absents RA FT.xlsx")


@st.cache_data(show_spinner="Complétion du registre selon la référence…", max_entries=3)
def completer(registre: bytes, reference: bytes, ft: bytes | None, ra: bytes | None,
              remplacer: bool) -> cas.ResultatCompletion:
    return cas.completer(registre, reference, ft, ra, cas.REMPLACEMENTS if remplacer else None)


@st.cache_data(show_spinner="Construction du nouveau registre au format de la référence…", max_entries=3)
def format_reference(registre: bytes, reference: bytes):
    return cas.au_format_reference(registre, reference)


@st.cache_data(show_spinner=False, max_entries=3)
def apercu(data: bytes, onglets: tuple) -> dict:
    return cas.apercu(data, list(onglets))


def _defaut(cle: str, chemin: Path) -> None:
    """Présélectionne un fichier du poste (si l'utilisateur n'a encore rien choisi)."""
    prec = f"_{cle}_local"
    if prec not in st.session_state and chemin.exists():
        st.session_state[prec] = str(chemin)


st.caption("Chaque colonne de la référence est recherchée dans le registre (casse, accents et espaces ignorés). "
           "**Présente : on n'y touche pas. Absente : elle est ajoutée à droite, avec l'en-tête de la référence, "
           "et remplie.** Exception (option ci-dessous) : Aire, Rendement moyen et Estimation moyenne de « Per farm » "
           "sont remplacés par les valeurs FT, sinon RA. Le registre chargé n'est jamais modifié : le résultat est "
           "une copie.")

# ------------------------------------------------------------------ fichiers
_defaut("compl_registre", REGISTRE_DEFAUT if REGISTRE_DEFAUT.exists() else FICHIERS_DEFAUT["OCEAN"])
_defaut("compl_reference", cas.REFERENCE_DEFAUT)
_defaut("conf_ra", FICHIERS_DEFAUT["RA"])
_defaut("fairtrade", FICHIERS_DEFAUT["FT"])
c1, c2, c3, c4 = st.columns(4)
with c1:
    nom_reg, data_reg = choisir_fichier("compl_registre", "Registre OCEAN à compléter", "Registre OCEAN",
                                        FICHIERS_DU_POSTE["OCEAN"],
                                        "Importez le registre OCEAN (onglets « Per farm » et « Per farmer »).")
with c2:
    nom_ref, data_ref = choisir_fichier("compl_reference", "Référence du registre", "Référence du registre OCEAN",
                                        cas.fichiers_reference,
                                        "Importez la référence (REFERENCE_REGISTRE_OCEAN.xlsx).")
with c3:  # FT et RA facultatifs : un seul suffit (ex. coopérative certifiée RA seulement)
    ft = choisir_fichier("fairtrade", "Référentiel Fairtrade", "Référentiel Fairtrade",
                         FICHIERS_DU_POSTE["FT"], "Importez le registre Fairtrade.", facultatif=True)
with c4:
    ra = choisir_fichier("conf_ra", "Référentiel RA", "Référentiel RA", FICHIERS_DU_POSTE["RA"],
                         "Importez le registre RA.", facultatif=True)
data_ft, data_ra = (ft[1] if ft else None), (ra[1] if ra else None)
st.caption("Les référentiels FT et RA donnent la Certification (« FT/RA » si le code est dans les deux, sinon « FT » "
           "ou « RA ») et servent de secours quand « Per farm » n'a pas de valeur. Un seul suffit.")
if ft is None and ra is None:
    st.warning("Aucun référentiel chargé : seules les colonnes de « Per farmer » déduites de « Per farm » seront "
               "remplies ; Certification, coordonnées et remplacements FT/RA ne seront pas faits.",
               icon=":material/warning:")

remplacer = st.toggle(
    "Remplacer dans « Per farm » l'Aire, le Rendement moyen et l'Estimation moyenne par les valeurs des référentiels",
    value=True, key="compl_remplacer",
    help="Aire (Ha) = « SUPERFICIE » du FT, sinon RA « 4. Superficie ». Rendement moyen (kg/ha) = « rendement moyen » du FT, sinon RA « 5. Estimation totale » ÷ « 4. Superficie ». "
         "Estimation moyenne (kg) = « Estimaion » du FT, sinon RA « 5. Estimation totale ». Sans valeur dans les "
         "référentiels, la valeur d'origine est gardée. « Per farmer » est ensuite calculé sur ces valeurs.")

try:
    res = completer(data_reg, data_ref, data_ft, data_ra, remplacer)
except (ValueError, KeyError) as exc:
    st.error(str(exc), title="Complétion impossible", icon=":material/error:")
    st.stop()

r = res.rapport
ajoutees = r[r["Statut"].isin([cas.AJOUTEE, cas.REMPLIE])]  # ajoutées, ou présentes vides remplies
remplacees = r[r["Statut"] == cas.REMPLACEE]
recalculees = r[r["Statut"] == cas.RECALCULEE]
presentes = r[r["Statut"].str.startswith("Déjà")]
absents = r[r["Statut"].str.startswith("Onglet absent")]

# ------------------------------------------------------------------ verdict
if len(remplacees):
    st.info("**Per farm** : " + " · ".join(
        f"{c} — {fmt(m)} valeur(s) remplacée(s) sur {fmt(n)}" for c, m, n in
        zip(remplacees["Colonne de la référence"], remplacees["Valeurs modifiées"], remplacees["Cellules remplies"]))
        + " (FT, sinon RA ; les autres étaient déjà identiques).", title="Valeurs remplacées",
        icon=":material/find_replace:")
if len(recalculees):
    st.info("**Per farmer** : " + " · ".join(
        f"{c} — {fmt(m)} valeur(s) recalculée(s) sur {fmt(n)}" for c, m, n in
        zip(recalculees["Colonne de la référence"], recalculees["Valeurs modifiées"], recalculees["Cellules remplies"]))
        + " (somme des valeurs remplacées de « Per farm »).", title="Valeurs recalculées", icon=":material/functions:")
if ajoutees.empty and remplacees.empty:
    st.success(f"« {nom_reg} » contient déjà les {fmt(len(r))} colonnes de la référence : rien à compléter.",
               title="Registre déjà complet", icon=":material/task_alt:")
if len(ajoutees):
    par_onglet = ajoutees.groupby("Onglet", sort=False).size()
    n_remplies = int((ajoutees["Statut"] == cas.REMPLIE).sum())
    st.info(f"**{fmt(len(ajoutees))} colonne(s) ajoutée(s) ou remplie(s)** "
            f"({', '.join(f'{fmt(n)} dans « {o.strip()} »' for o, n in par_onglet.items())}) · "
            + (f"dont {fmt(n_remplies)} présente(s) mais vide(s), remplie(s) en place · " if n_remplies else "")
            + f"{fmt(len(presentes))} déjà présente(s), laissées telles quelles.",
            title="Colonnes à compléter", icon=":material/playlist_add:")
if len(ajoutees) or len(remplacees):
    st.download_button(
        "Télécharger le registre complété (Excel)", res.fichier, f"{Path(nom_reg).stem} - complété.xlsx",
        mime=XLSX, type="primary", icon=":material/download:", on_click="ignore", key="compl_export",
        help="Copie du registre avec les colonnes de la référence qui manquaient, ajoutées à droite et remplies, "
             "et (si l'option est active) Aire, Rendement et Estimation de « Per farm » remplacés par les valeurs FT/RA. "
             "Les autres colonnes, les formules et les autres onglets ne sont pas modifiés.")
if len(absents):
    st.warning(f"Onglet(s) de la référence absent(s) du registre : "
               f"{', '.join(sorted(set(absents['Onglet'])))} — non traité(s).", icon=":material/warning:")

with st.container(horizontal=True):
    st.metric("Colonnes de la référence", fmt(len(r)), border=True)
    st.metric("Déjà présentes", fmt(len(presentes) + len(remplacees) + len(recalculees)), border=True,
              help=f"dont {fmt(len(remplacees))} remplacée(s) et {fmt(len(recalculees))} recalculée(s)")
    st.metric("Ajoutées ou remplies", fmt(len(ajoutees)), border=True)
    st.metric("Cellules remplies", fmt(ajoutees["Cellules remplies"].sum()), border=True,
              help=f"{fmt(ajoutees['Lignes sans valeur'].sum())} cellule(s) restée(s) vide(s)")

# ------------------------------------------------------------------ détail par onglet
with st.container(key="carte-compl-rapport"):
    hb.entete_carte("Colonnes de la référence", "Statut de chaque colonne, règle de remplissage et source des valeurs")
    onglets = list(dict.fromkeys(r["Onglet"]))
    for onglet, nom in zip(st.tabs([o.strip() for o in onglets]), onglets):
        with onglet:
            t = r[r["Onglet"] == nom].drop(columns="Onglet")
            if not t["Statut"].isin([cas.AJOUTEE, cas.REMPLIE, cas.REMPLACEE, cas.RECALCULEE]).any():
                t = t[["Colonne de la référence", "Statut"]]
            st.dataframe(t, hide_index=True, alt=f"Colonnes de la référence : onglet {nom.strip()}",
                         column_config={"Règle": st.column_config.TextColumn(width="large")})

# ------------------------------------------------------------------ aperçu
if len(ajoutees) or len(remplacees) or len(recalculees):
    with st.container(key="carte-compl-apercu"):
        hb.entete_carte("Aperçu du registre complété", "Colonnes ajoutées (en fin de tableau) ou remplacées · "
                                                         "« Ligne » = ligne Excel")
        modifies = pd.concat([ajoutees, remplacees, recalculees])
        tables = apercu(res.fichier, tuple(dict.fromkeys(modifies["Onglet"])))
        for onglet, (nom, tab) in zip(st.tabs([n.strip() for n in tables]), tables.items()):
            with onglet:
                nouvelles = list(modifies.loc[modifies["Onglet"].str.strip() == nom.strip(), "Colonne de la référence"])
                voulues = {canon(c) for c in nouvelles} | {canon("Code Plantation")}
                garder = [c for c in tab.columns if c == tab.columns[0] or canon(c) in voulues]
                toutes = st.toggle("Afficher toutes les colonnes", key=f"compl_toutes_{nom}")
                vue = tab if toutes else tab[garder]
                st.dataframe(pour_affichage(vue), height=420, alt=f"Aperçu de l'onglet {nom.strip()} complété")

# ------------------------------------------------------------------ export du registre après traitement
with st.container(key="carte-compl-export"):
    hb.entete_carte("Export du registre après traitement",
                    "Deux formats : le registre chargé enrichi, ou un nouveau registre au format de la référence")
    try:
        nouveau, bilan = format_reference(res.fichier, data_ref)
    except (ValueError, KeyError) as exc:
        st.error(str(exc), title="Format de la référence impossible", icon=":material/error:")
        nouveau, bilan = None, None
    if bilan is not None:
        st.caption("**Nouveau registre au format de la référence** : le modèle de référence rempli avec les données "
                   "traitées — seulement ses onglets et ses colonnes, dans son ordre (en-têtes, listes déroulantes et "
                   "mises en forme du modèle). Les colonnes propres au registre chargé ne sont pas reprises.")
        st.dataframe(bilan, hide_index=True, alt="Bilan du nouveau registre au format de la référence")
    with st.container(horizontal=True):
        if nouveau is not None:
            st.download_button(
                "Télécharger le nouveau registre au format de la référence (Excel)", nouveau,
                f"{Path(nom_reg).stem} - nouveau registre.xlsx", mime=XLSX,
                icon=":material/download:", on_click="ignore", key="compl_export_reference",
                help="Onglets et colonnes de la référence uniquement, remplis avec le registre après traitement.")
        st.download_button(
            "Télécharger le registre chargé enrichi (Excel)", res.fichier, f"{Path(nom_reg).stem} - complété.xlsx", mime=XLSX,
            icon=":material/download:", on_click="ignore", key="compl_export_bas",
            help="Le registre chargé avec toutes ses colonnes et ses autres onglets, plus les colonnes ajoutées et les "
                 "valeurs remplacées.")
