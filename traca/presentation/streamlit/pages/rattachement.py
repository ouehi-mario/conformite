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
from traca.presentation.streamlit.feuilles import XLSX, choisir_fichier, pour_affichage
from traca.presentation.streamlit.format import fmt

COLONNES = ["Ligne OCEAN", "Motif", "Code plantation", "Planteur actuel", "Planteur proposé", "Superficie (ha)",
            "RA proposé · superficie", "RA proposé · GPS", "RA actuel · superficie", "RA actuel · GPS"]


@st.cache_data(show_spinner="Recherche des parcelles mal rattachées…", max_entries=3)
def analyser(ocean: bytes, ra: bytes) -> cas.Analyse:
    return cas.analyser(ocean, ra)


@st.cache_data(show_spinner="Préparation du registre avec les parcelles rattachées…", max_entries=3)
def rattacher(ocean: bytes, ra: bytes, lignes: tuple[int, ...]) -> tuple[bytes, pd.DataFrame]:
    return cas.rattacher(ocean, analyser(ocean, ra), set(lignes))


def choisir(table: pd.DataFrame, coche: bool, cle: str) -> list[int]:
    """Tableau avec une case « Rattacher » (cochée par défaut si `coche`) ; renvoie les lignes Excel cochées."""
    t = table[COLONNES].copy()
    t.insert(0, "Rattacher", coche)
    vue = pour_affichage(t)
    edite = st.data_editor(
        vue, hide_index=True, key=cle, height=min(38 + 35 * len(vue), 520),
        disabled=[c for c in vue.columns if c != "Rattacher"],
        column_config={"Rattacher": st.column_config.CheckboxColumn(
                           "Rattacher", help="Rattacher la parcelle au planteur proposé dans la copie du registre"),
                       "Ligne OCEAN": st.column_config.NumberColumn("Ligne OCEAN", format="%d"),
                       "Superficie (ha)": st.column_config.NumberColumn("Superficie (ha)", format="%.4f"),
                       "Motif": st.column_config.TextColumn("Motif", width="large")})
    lignes = [int(l) for l, r in zip(t["Ligne OCEAN"], edite["Rattacher"]) if r]
    st.caption(f"{fmt(len(lignes))} parcelle(s) cochée(s) sur {fmt(len(t))}.")
    return lignes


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
              delta="aucune" if t.empty else "code plantation ≠ Farmer Code",
              delta_color="green" if t.empty else "orange", delta_arrow="off")
    st.metric("À rattacher", fmt(len(auto)), border=True, help="Superficie et GPS du RA concordent avec le planteur "
                                                                "du code plantation, pas avec le planteur actuel.")
    st.metric("À vérifier", fmt(len(verif)), border=True,
              delta="aucune" if verif.empty else "contrôle terrain",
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
if not auto.empty:
    with st.container(key="carte-rat-auto"):
        hb.entete_carte("À rattacher", "Preuves du RA concordantes · décochez une parcelle pour la laisser où elle est "
                                       f"· « Ligne OCEAN » = ligne Excel de « {an.onglet_parcelles} »")
        choisies += choisir(auto, True, f"rat_auto_{nom}_{len(ocean)}")
if not verif.empty:
    with st.container(key="carte-rat-verif"):
        hb.entete_carte("À vérifier", "Preuves insuffisantes ou contradictoires · cochez une parcelle après "
                                      "vérification pour la rattacher au planteur proposé")
        choisies += choisir(verif, False, f"rat_verif_{nom}_{len(ocean)}")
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
                                         "parcelles cochées · « Per farmer » : totaux recalculés")
    recap = pd.DataFrame()
    with st.container(horizontal=True):
        if choisies:
            try:
                fichier, recap = rattacher(ocean, ra, tuple(sorted(choisies)))
            except ValueError as exc:
                st.error(str(exc), title="Rattachement impossible", icon=":material/error:")
            else:
                st.download_button(
                    f"Télécharger le registre avec {fmt(len(choisies))} parcelle(s) rattachée(s) (Excel)", fichier,
                    f"{Path(nom).stem} - parcelles rattachées.xlsx", mime=XLSX, type="primary",
                    icon=":material/download:", on_click="ignore", key="rat_export",
                    help="Seules les cellules modifiées changent ; les autres onglets, les formules et la mise en "
                         "forme sont gardés. Le fichier chargé n'est pas modifié.")
        liste = exporter_tableaux(None, [
            ("Parcelles mal rattachées", "Décision proposée pour chaque parcelle dont le code plantation désigne un "
             "autre planteur que son Farmer Code (« Ligne OCEAN » = ligne Excel de Per farm).",
             t[["Décision"] + COLONNES].assign(**{"Rattachée dans l'export": t["Ligne OCEAN"].isin(choisies)
                                                  .map({True: "oui", False: "non"})})),
            ("Totaux Per farmer", "Totaux des planteurs qui gagnent ou perdent une parcelle, avant et après "
             "rattachement.", recap)])
        st.download_button("Télécharger la liste à vérifier (Excel)", liste,
                           f"{Path(nom).stem} - parcelles mal rattachées.xlsx", mime=XLSX,
                           icon=":material/download:", on_click="ignore", key="rat_liste",
                           help="Toutes les parcelles mal rattachées, avec la décision et les preuves du RA, pour le "
                                "contrôle terrain.")
    if not choisies:
        st.caption("Aucune parcelle cochée : rien à rattacher.")
    elif not recap.empty:
        sans = recap[recap["Parcelles après"] == 0]
        with st.expander(f"Totaux recalculés dans « {an.onglet_planteurs} » ({fmt(len(recap))} planteur(s))",
                         icon=":material/functions:"):
            st.dataframe(pour_affichage(recap), hide_index=True, alt="Totaux des planteurs avant et après")
        if len(sans):
            st.info(f"Après rattachement, {fmt(len(sans))} planteur(s) n'ont plus de parcelle (totaux mis à 0). "
                    "Vérifiez d'abord les parcelles « à vérifier » : la leur y est peut-être.",
                    icon=":material/person_remove:")
