"""Page : cohérence interne du registre OCEAN. Retire les producteurs de « Per farmer » qui n'ont plus de
parcelle dans « Per farm », et les parcelles de « Per farm » dont le producteur n'est pas dans « Per farmer ».
Le fichier chargé n'est jamais modifié : le résultat est une copie. Logique : traca.application.sans_parcelle."""

from pathlib import Path

import pandas as pd
import streamlit as st

from traca.application import sans_parcelle as cas
from traca.application.conformite import FICHIERS_DU_POSTE
from traca.presentation.streamlit import habillage as hb
from traca.presentation.streamlit import ui
from traca.presentation.streamlit.feuilles import XLSX, choisir_fichier, entetes_courts, pour_affichage
from traca.presentation.streamlit.format import fmt


@st.cache_data(show_spinner="Recherche des producteurs sans parcelle et des parcelles sans producteur…",
               max_entries=3)
def analyser(data: bytes) -> cas.Analyse:
    return cas.analyser(data)


@st.cache_data(show_spinner="Préparation du registre nettoyé…", max_entries=3)
def nettoyer(data: bytes, planteurs: tuple[int, ...], parcelles: tuple[int, ...]) -> bytes:
    return cas.registre_nettoye(data, analyser(data), set(planteurs), set(parcelles))


def choisir(table: pd.DataFrame, a_cocher: str, cle: str, aide: str) -> tuple[int, ...]:
    """Tableau avec une case « Retirer » (cochée si le motif est `a_cocher`) ; renvoie les lignes Excel cochées."""
    t = table.copy()
    t.insert(0, "Retirer", t["Motif"] == a_cocher)
    vue = pour_affichage(t)
    edite = st.data_editor(
        vue, hide_index=True, key=cle, height=min(38 + 35 * len(vue), 560),
        disabled=[c for c in vue.columns if c != "Retirer"],
        column_config={"Retirer": st.column_config.CheckboxColumn("Retirer", help=aide),
                       "Ligne OCEAN": st.column_config.NumberColumn("Ligne OCEAN", format="%d"),
                       "Motif": st.column_config.TextColumn("Motif", width="medium"),
                       **entetes_courts([c for c in vue.columns if c not in ("Retirer", "Ligne OCEAN", "Motif")])})
    lignes = tuple(sorted(int(l) for l, r in zip(t["Ligne OCEAN"], edite["Retirer"]) if r))
    st.caption(f"{fmt(len(lignes))} ligne(s) cochée(s) sur {fmt(len(t))}.")
    return lignes


st.caption("Chaque producteur de « Per farmer » est recherché dans « Per farm » du **même registre**, et chaque "
           "parcelle de « Per farm » dans « Per farmer » (code planteur, espaces et casse ignorés). Cochez les "
           "producteurs sans parcelle et les parcelles sans producteur à retirer, puis téléchargez la copie du "
           "registre : seules ces lignes sont supprimées ; les autres onglets, les formules et la mise en forme sont "
           "gardés. **Le fichier chargé n'est jamais modifié.**")

# Même fichier que la page Conformité (clé « conf_ocean »).
nom, data = choisir_fichier("conf_ocean", "Registre OCEAN", "Registre OCEAN", FICHIERS_DU_POSTE["OCEAN"],
                            "Importez le registre OCEAN (onglets « Per farmer » et « Per farm »).")
try:
    an = analyser(data)
except (ValueError, KeyError) as exc:
    st.error(str(exc), title="Lecture impossible", icon=":material/error:")
    st.stop()

sans, orph = an.planteurs, an.orphelines
n_verif_pl = int((sans["Motif"] == cas.A_VERIFIER).sum())
n_verif_pa = int((orph["Motif"] == cas.A_VERIFIER_PARCELLE).sum())


def _delta(n: int, n_verif: int, vide: str) -> str:
    if not n:
        return ui.etiquette("green", vide)
    return ui.etiquette("orange", f"{fmt(n - n_verif)} à retirer" + (f" · {fmt(n_verif)} à vérifier" if n_verif else ""))


with st.container(horizontal=True):
    st.metric("Producteurs dans « Per farmer »", fmt(an.nb_planteurs), border=True)
    st.metric("Parcelles dans « Per farm »", fmt(an.nb_parcelles), border=True)
    st.metric("Producteurs sans parcelle", fmt(len(sans)), border=True,
              delta=_delta(len(sans), n_verif_pl, "aucun"),
              delta_color="green" if sans.empty else "orange", delta_arrow="off")
    st.metric("Parcelles sans producteur", fmt(len(orph)), border=True,
              delta=_delta(len(orph), n_verif_pa, "aucune"),
              delta_color="green" if orph.empty else "orange", delta_arrow="off")

if sans.empty and orph.empty:
    st.success(f"Chaque producteur de « {an.onglet_planteurs} » a au moins une parcelle et chaque parcelle de "
               f"« {an.onglet_parcelles} » a son producteur : rien à retirer.",
               title="Registre cohérent", icon=":material/task_alt:")
    st.stop()

lignes_pl: tuple[int, ...] = ()
lignes_pa: tuple[int, ...] = ()
if not sans.empty:
    with st.container(key="carte-sp-liste"):
        hb.entete_carte("Producteurs sans parcelle", "Cochez ceux à retirer · « Ligne OCEAN » = ligne Excel de "
                                                     f"l'onglet « {an.onglet_planteurs} »")
        if n_verif_pl:
            st.info(f"{fmt(n_verif_pl)} producteur(s) ont des parcelles dans « Per farm » sous un code écrit "
                    "autrement (tiret, espace, zéro…). Ils ne sont pas cochés : vérifiez avant de les retirer.",
                    icon=":material/fact_check:")
        lignes_pl = choisir(sans, cas.SANS_PARCELLE, f"sp_choix_{nom}_{len(data)}",
                            "Supprimer ce producteur de la copie du registre")

if not orph.empty:
    with st.container(key="carte-sp-orphelines"):
        hb.entete_carte("Parcelles sans producteur", "Cochez celles à retirer · « Ligne OCEAN » = ligne Excel de "
                                                     f"l'onglet « {an.onglet_parcelles} »")
        if n_verif_pa:
            st.info(f"{fmt(n_verif_pa)} parcelle(s) ont leur producteur dans « Per farmer » sous un code écrit "
                    "autrement (tiret, espace, zéro…). Elles ne sont pas cochées : vérifiez avant de les retirer.",
                    icon=":material/fact_check:")
        lignes_pa = choisir(orph, cas.SANS_PRODUCTEUR, f"sp_parcelles_{nom}_{len(data)}",
                            "Supprimer cette parcelle de la copie du registre")

# ------------------------------------------------------------------ export
with st.container(key="carte-sp-export"):
    hb.entete_carte("Registre nettoyé", "Copie du registre chargé sans les lignes cochées")
    if not lignes_pl and not lignes_pa:
        st.caption("Aucune ligne cochée : rien à retirer.")
    else:
        try:
            fichier = nettoyer(data, lignes_pl, lignes_pa)
        except ValueError as exc:
            st.error(str(exc), title="Suppression impossible", icon=":material/error:")
        else:
            quoi = " et ".join(x for x in (f"{fmt(len(lignes_pl))} producteur(s)" if lignes_pl else "",
                                           f"{fmt(len(lignes_pa))} parcelle(s)" if lignes_pa else "") if x)
            st.download_button(
                f"Télécharger le registre sans ces {quoi} (Excel)", fichier,
                f"{Path(nom).stem} - nettoyé.xlsx", mime=XLSX, type="primary",
                icon=":material/download:", on_click="ignore", key="sp_export",
                help=f"Copie de « {nom} » sans les lignes cochées de « {an.onglet_planteurs} » et de "
                     f"« {an.onglet_parcelles} ». Le fichier chargé n'est pas modifié.")
