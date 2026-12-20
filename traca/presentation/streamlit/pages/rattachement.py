"""Page : rattacher au bon planteur les parcelles de « Per farm » rangées sous un autre planteur que celui de
leur code plantation, avec le RA comme preuve (superficie et GPS). Les fichiers chargés ne sont jamais
modifiés : le résultat est une copie. Logique : traca.application.rattachement / traca.domaine.rattachement."""

from pathlib import Path

import pandas as pd
import streamlit as st

from traca.application import rattachement as cas
from traca.application.conformite import FICHIERS_DU_POSTE
from traca.domaine.rattachement import TOLERANCE_GPS, TOLERANCE_HA
from traca.infrastructure.excel.conformite import exporter_tableaux
from traca.presentation.streamlit import habillage as hb
from traca.presentation.streamlit import ui
from traca.presentation.streamlit.feuilles import XLSX, choisir_fichier, pour_affichage
from traca.presentation.streamlit.format import fmt

COLONNES = ["Ligne OCEAN", "Motif", "Code plantation", "Planteur actuel", "Planteur proposé", "Superficie (ha)",
            "RA proposé · superficie", "RA proposé · GPS", "RA actuel · superficie", "RA actuel · GPS"]
VALEURS_RA = ["Unité RA", "RA · superficie", "RA · latitude", "RA · longitude"]
REMPLACER = "Remplacer par le RA"


@st.cache_data(show_spinner="Recherche des parcelles mal rattachées…", max_entries=3)
def analyser(ocean: bytes, ra: bytes) -> cas.Analyse:
    return cas.analyser(ocean, ra)


@st.cache_data(show_spinner="Préparation du registre avec les parcelles rattachées…", max_entries=3)
def rattacher(ocean: bytes, ra: bytes, lignes: tuple[int, ...],
              remplacer: tuple[int, ...]) -> tuple[bytes, pd.DataFrame]:
    return cas.rattacher(ocean, analyser(ocean, ra), set(lignes), set(remplacer))


def choisir(table: pd.DataFrame, coche, cle: str, remplacer=None) -> tuple[list[int], list[int]]:
    """Tableau avec une case « Rattacher » (valeur par défaut `coche` : booléen ou série) et, si `remplacer`
    est donné, une case « Remplacer par le RA ». Renvoie (lignes à rattacher, lignes à remplacer)."""
    t = table[COLONNES + (VALEURS_RA if remplacer is not None else [])].copy()
    if remplacer is not None:
        t.insert(0, REMPLACER, remplacer)
    t.insert(0, "Rattacher", coche)
    vue = pour_affichage(t)
    edite = st.data_editor(
        vue, hide_index=True, key=cle, height=min(38 + 35 * len(vue), 520),
        disabled=[c for c in vue.columns if c not in ("Rattacher", REMPLACER)],
        column_config={"Rattacher": st.column_config.CheckboxColumn(
                           "Rattacher", help="Rattacher la parcelle au planteur proposé dans la copie du registre"),
                       REMPLACER: st.column_config.CheckboxColumn(
                           REMPLACER, help="Reprendre dans « Per farm » la superficie, la latitude et la longitude "
                                           "de l'unité RA du planteur proposé (estimation = rendement × superficie)"),
                       "Ligne OCEAN": st.column_config.NumberColumn("Ligne OCEAN", format="%d"),
                       "Superficie (ha)": st.column_config.NumberColumn("Superficie (ha)", format="%.4f"),
                       "RA · superficie": st.column_config.NumberColumn("RA · superficie", format="%.4f"),
                       "RA · latitude": st.column_config.NumberColumn("RA · latitude", format="%.6f"),
                       "RA · longitude": st.column_config.NumberColumn("RA · longitude", format="%.6f"),
                       "Motif": st.column_config.TextColumn("Motif", width="large")})
    lignes = [int(l) for l, r in zip(t["Ligne OCEAN"], edite["Rattacher"]) if r]
    remplacees = ([int(l) for l, r in zip(t["Ligne OCEAN"], edite[REMPLACER]) if r]
                  if remplacer is not None else [])
    st.caption(f"{fmt(len(lignes))} parcelle(s) à rattacher sur {fmt(len(t))}"
               + (f" · {fmt(len(remplacees))} à remplacer par le RA." if remplacer is not None else "."))
    return lignes, remplacees


st.caption(
    "Une parcelle est **mal rattachée** quand son code plantation désigne un autre planteur que son « Farmer Code » "
    "(ex. « CL-0025 _P1 » rangée sous CL-0026). Le RA sert de preuve : elle est proposée **au rattachement** si le "
    "planteur de son code est dans « Per farmer » et si sa superficie (± "
    f"{str(TOLERANCE_HA).replace('.', ',')} ha) **et** ses coordonnées (± {str(TOLERANCE_GPS).replace('.', ',')}°, "
    "environ 200 m) concordent avec une unité de ce planteur dans le RA, et pas avec le planteur actuel. Sinon "
    "elle est **à vérifier**. Le genre et la section de « Per farm » sont recopiés du planteur : ce ne sont pas des "
    "preuves. **Les fichiers chargés ne sont jamais modifiés.**")

# Mêmes fichiers que la page Conformité (clés « conf_ocean » et « conf_ra »).
c1, c2 = st.columns(2)
with c1:
    nom, ocean = choisir_fichier("conf_ocean", "Registre OCEAN", "Registre OCEAN", FICHIERS_DU_POSTE["OCEAN"],
                                 "Importez le registre OCEAN (onglets « Per farmer » et « Per farm »).")
with c2:
    _, ra = choisir_fichier("conf_ra", "Référentiel RA", "Référentiel RA", FICHIERS_DU_POSTE["RA"],
                            "Importez le registre RA (onglet « 3. Unité agricole » : superficie et coordonnées).")
try:
    an = analyser(ocean, ra)
except (ValueError, KeyError) as exc:
    st.error(str(exc), title="Lecture impossible", icon=":material/error:")
    st.stop()

t = an.parcelles
auto, verif = t[t["Décision"] == cas.RATTACHER], t[t["Décision"] == cas.A_VERIFIER]
with st.container(horizontal=True):
    st.metric("Parcelles dans « Per farm »", fmt(an.nb_parcelles), border=True)
    st.metric("Mal rattachées", fmt(len(t)), border=True,
              delta=ui.etiquette("green", "aucune") if t.empty else ui.etiquette("orange", "code plantation ≠ Farmer Code"),
              delta_color="green" if t.empty else "orange", delta_arrow="off")
    st.metric("À rattacher", fmt(len(auto)), border=True, help="Superficie et GPS du RA concordent avec le planteur "
                                                                "du code plantation, pas avec le planteur actuel.")
    st.metric("À vérifier", fmt(len(verif)), border=True,
              delta=ui.etiquette("green", "aucune") if verif.empty else ui.etiquette("orange", "contrôle terrain"),
              delta_color="green" if verif.empty else "orange", delta_arrow="off")

if t.empty:
    st.success(f"Chaque parcelle de « {an.onglet_parcelles} » est rangée sous le planteur de son code plantation.",
               title="Rien à rattacher", icon=":material/task_alt:")
    st.stop()

st.warning("Faites le rattachement **avant** de retirer les producteurs sans parcelle (page « Producteurs sans "
           "parcelle ») : le décalage se fait en chaîne, et un producteur qui paraît sans parcelle a souvent la sienne "
           "rangée sous un voisin. Ouvrez ensuite le registre rattaché dans cette page-là.",
           icon=":material/swap_horiz:")

choisies: list[int] = []
remplacees: list[int] = []
if not auto.empty:
    with st.container(key="carte-rat-auto"):
        hb.entete_carte("À rattacher", "Preuves du RA concordantes · décochez une parcelle pour la laisser où elle est "
                                       f"· « Ligne OCEAN » = ligne Excel de « {an.onglet_parcelles} »")
        choisies += choisir(auto, True, f"rat_auto_{nom}_{len(ocean)}")[0]
if not verif.empty:
    with st.container(key="carte-rat-verif"):
        hb.entete_carte("À vérifier", "Preuves insuffisantes ou contradictoires · cochez une parcelle après "
                                      "vérification pour la rattacher au planteur proposé")
        n_rempl = int(verif["_remplacable"].sum())
        if n_rempl:
            st.info(f"**{fmt(n_rempl)} parcelle(s) ont une superficie ou un GPS différents du RA.** « {REMPLACER} » "
                    "reprend dans « Per farm » la superficie, la latitude et la longitude de l'unité RA du planteur "
                    "proposé (celle dont la superficie est la plus proche : colonnes « Unité RA » et « RA · … ») ; "
                    "l'estimation devient rendement × superficie. Le polygone (wkt_geom) n'est pas modifié. Cochées "
                    "par défaut, ainsi que « Rattacher » quand c'était le seul obstacle.",
                    icon=":material/sync_alt:")
        r, v = choisir(verif, verif["_seulement_valeurs"] & verif["_rattachable"],
                       f"rat_verif_{nom}_{len(ocean)}", remplacer=verif["_remplacable"])
        choisies += r
        hors = sorted(set(v) - set(verif.loc[verif["_remplacable"], "Ligne OCEAN"]))
        if hors:
            st.warning(f"{fmt(len(hors))} parcelle(s) cochée(s) « {REMPLACER} » n'ont pas de valeur RA à reprendre "
                       "(superficie et GPS déjà concordants, ou planteur absent du RA). Lignes : "
                       + ", ".join(map(str, hors)) + ".", icon=":material/info:")
        remplacees = [l for l in v if l not in hors]
        possibles = set(t.loc[t["_rattachable"], "Ligne OCEAN"])
        refusees = sorted(set(choisies) - possibles)
        if refusees:
            st.warning(f"{fmt(len(refusees))} parcelle(s) cochée(s) ne peuvent pas être rattachées : leur planteur "
                       "n'est pas (une seule fois) dans « Per farmer ». Ajoutez-le d'abord au registre. Lignes : "
                       + ", ".join(map(str, refusees)) + ".", icon=":material/person_off:")
            choisies = [l for l in choisies if l in possibles]

# ------------------------------------------------------------------ export
with st.container(key="carte-rat-export"):
    hb.entete_carte("Registre rattaché", "Copie du registre chargé · « Per farm » : Farmer Code, genre et section des "
                                         "parcelles cochées, valeurs reprises du RA · « Per farmer » : totaux "
                                         "recalculés · cellules modifiées en orange, détail dans l'onglet "
                                         "« Modifications »")
    recap = pd.DataFrame()
    with st.container(horizontal=True):
        if choisies or remplacees:
            try:
                fichier, recap = rattacher(ocean, ra, tuple(sorted(choisies)), tuple(sorted(remplacees)))
            except ValueError as exc:
                st.error(str(exc), title="Rattachement impossible", icon=":material/error:")
            else:
                st.download_button(
                    "Télécharger le registre avec " + " et ".join(x for x in (
                        f"{fmt(len(choisies))} parcelle(s) rattachée(s)" if choisies else "",
                        f"{fmt(len(remplacees))} parcelle(s) reprise(s) du RA" if remplacees else "") if x)
                    + " (Excel)", fichier,
                    f"{Path(nom).stem} - parcelles rattachées.xlsx", mime=XLSX, type="primary",
                    icon=":material/download:", on_click="ignore", key="rat_export",
                    help="Seules les cellules modifiées changent : elles sont surlignées en orange, et l'onglet "
                         "« Modifications » (ajouté à la fin) donne pour chacune l'ancienne et la nouvelle valeur et le "
                         "motif. Les autres onglets, les formules et la mise en forme sont gardés. Le fichier chargé "
                         "n'est pas modifié : chargez le fichier téléchargé pour voir le registre après rattachement.")
        liste = exporter_tableaux(None, [
            ("Parcelles mal rattachées", "Décision proposée pour chaque parcelle dont le code plantation désigne un "
             "autre planteur que son Farmer Code (« Ligne OCEAN » = ligne Excel de Per farm).",
             t[["Décision"] + COLONNES + VALEURS_RA].assign(**{
                 "Rattachée dans l'export": t["Ligne OCEAN"].isin(choisies).map({True: "oui", False: "non"}),
                 "Reprise du RA dans l'export": t["Ligne OCEAN"].isin(remplacees).map({True: "oui", False: "non"})})),
            ("Totaux Per farmer", "Totaux des planteurs qui gagnent ou perdent une parcelle, avant et après "
             "rattachement.", recap)])
        st.download_button("Télécharger la liste à vérifier (Excel)", liste,
                           f"{Path(nom).stem} - parcelles mal rattachées.xlsx", mime=XLSX,
                           icon=":material/download:", on_click="ignore", key="rat_liste",
                           help="Toutes les parcelles mal rattachées, avec la décision et les preuves du RA, pour le "
                                "contrôle terrain.")
    if not choisies and not remplacees:
        st.caption("Aucune parcelle cochée : rien à rattacher ni à remplacer.")
    elif not recap.empty:
        sans = recap[recap["Parcelles après"] == 0]
        with st.expander(f"Totaux recalculés dans « {an.onglet_planteurs} » ({fmt(len(recap))} planteur(s))",
                         icon=":material/functions:"):
            st.dataframe(pour_affichage(recap), hide_index=True, alt="Totaux des planteurs avant et après")
        if len(sans):
            st.info(f"Après rattachement, {fmt(len(sans))} planteur(s) n'ont plus de parcelle (totaux mis à 0). "
                    "Vérifiez d'abord les parcelles « à vérifier » : la leur y est peut-être.",
                    icon=":material/person_remove:")
