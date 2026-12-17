"""Page : retirer du registre OCEAN les producteurs de « Per farmer » qui n'ont plus de parcelle dans
« Per farm » du même registre. Le fichier chargé n'est jamais modifié : le résultat est une copie.
Logique : traca.application.sans_parcelle."""

from pathlib import Path

import streamlit as st

from traca.application import sans_parcelle as cas
from traca.application.conformite import FICHIERS_DU_POSTE
from traca.presentation.streamlit import habillage as hb
from traca.presentation.streamlit.feuilles import XLSX, choisir_fichier, entetes_courts, pour_affichage
from traca.presentation.streamlit.format import fmt


@st.cache_data(show_spinner="Recherche des producteurs sans parcelle…", max_entries=3)
def analyser(data: bytes) -> cas.Analyse:
    return cas.analyser(data)


@st.cache_data(show_spinner="Préparation du registre sans ces producteurs…", max_entries=3)
def nettoyer(data: bytes, lignes: tuple[int, ...]) -> bytes:
    return cas.registre_sans_planteurs(data, analyser(data), set(lignes))


st.caption("Chaque producteur de l'onglet « Per farmer » est recherché dans « Per farm » du **même registre** "
           "(code planteur, espaces et casse ignorés). Ceux qui n'y ont aucune parcelle sont listés : cochez ceux à "
           "retirer, puis téléchargez la copie du registre. Seules leurs lignes de « Per farmer » sont supprimées ; "
           "les autres onglets, les formules et la mise en forme sont gardés. **Le fichier chargé n'est jamais "
           "modifié.**")

# Même fichier que la page Conformité (clé « conf_ocean »).
nom, data = choisir_fichier("conf_ocean", "Registre OCEAN", "Registre OCEAN", FICHIERS_DU_POSTE["OCEAN"],
                            "Importez le registre OCEAN (onglets « Per farmer » et « Per farm »).")
try:
    an = analyser(data)
except (ValueError, KeyError) as exc:
    st.error(str(exc), title="Lecture impossible", icon=":material/error:")
    st.stop()

sans, orph = an.planteurs, an.orphelines
n_verif = int((sans["Motif"] == cas.A_VERIFIER).sum())
with st.container(horizontal=True):
    st.metric("Producteurs dans « Per farmer »", fmt(an.nb_planteurs), border=True)
    st.metric("Parcelles dans « Per farm »", fmt(an.nb_parcelles), border=True)
    st.metric("Producteurs sans parcelle", fmt(len(sans)), border=True,
              delta="aucun" if sans.empty else f"{fmt(len(sans) - n_verif)} à retirer"
              + (f" · {fmt(n_verif)} à vérifier" if n_verif else ""),
              delta_color="green" if sans.empty else "orange", delta_arrow="off")
    st.metric("Parcelles sans producteur", fmt(len(orph)), border=True,
              delta="aucune" if orph.empty else "planteur absent de « Per farmer »",
              delta_color="green" if orph.empty else "orange", delta_arrow="off",
              help="Parcelles de « Per farm » dont le code planteur n'est pas dans « Per farmer ». "
                   "Information seulement : elles ne sont pas supprimées ici.")

if sans.empty:
    st.success(f"Tous les producteurs de « {an.onglet_planteurs} » ont au moins une parcelle : rien à retirer.",
               title="Registre cohérent", icon=":material/task_alt:")
else:
    with st.container(key="carte-sp-liste"):
        hb.entete_carte("Producteurs sans parcelle", "Cochez ceux à retirer · « Ligne OCEAN » = ligne Excel de "
                                                     f"l'onglet « {an.onglet_planteurs} »")
        if n_verif:
            st.info(f"{fmt(n_verif)} producteur(s) ont des parcelles dans « Per farm » sous un code écrit autrement "
                    "(tiret, espace, zéro…). Ils ne sont pas cochés : vérifiez avant de les retirer.",
                    icon=":material/fact_check:")
        table = sans.copy()
        table.insert(0, "Retirer", table["Motif"] == cas.SANS_PARCELLE)
        vue = pour_affichage(table)
        edite = st.data_editor(
            vue, hide_index=True, key=f"sp_choix_{nom}_{len(data)}", height=min(38 + 35 * len(vue), 560),
            disabled=[c for c in vue.columns if c != "Retirer"],
            column_config={"Retirer": st.column_config.CheckboxColumn("Retirer", help="Supprimer ce producteur "
                                                                                      "de la copie du registre"),
                           "Ligne OCEAN": st.column_config.NumberColumn("Ligne OCEAN", format="%d"),
                           "Motif": st.column_config.TextColumn("Motif", width="medium"),
                           **entetes_courts([c for c in vue.columns if c not in ("Retirer", "Ligne OCEAN", "Motif")])})
        lignes = tuple(sorted(int(l) for l, r in zip(table["Ligne OCEAN"], edite["Retirer"]) if r))
        if not lignes:
            st.caption("Aucun producteur coché : rien à retirer.")
        else:
            try:
                fichier = nettoyer(data, lignes)
            except ValueError as exc:
                st.error(str(exc), title="Suppression impossible", icon=":material/error:")
            else:
                st.download_button(
                    f"Télécharger le registre sans ces {fmt(len(lignes))} producteur(s) (Excel)", fichier,
                    f"{Path(nom).stem} - sans producteurs sans parcelle.xlsx", mime=XLSX, type="primary",
                    icon=":material/download:", on_click="ignore", key="sp_export",
                    help=f"Copie de « {nom} » sans les lignes cochées de « {an.onglet_planteurs} » (lignes "
                         + ", ".join(map(str, lignes)) + "). Le fichier chargé n'est pas modifié.")

if not orph.empty:
    with st.container(key="carte-sp-orphelines"):
        hb.entete_carte("Parcelles sans producteur", "Information seulement · parcelles de « Per farm » dont le "
                                                     "planteur n'est pas dans « Per farmer »")
        vue = pour_affichage(orph)
        st.dataframe(vue, hide_index=True, height=min(38 + 35 * len(vue), 420),
                     alt="Parcelles dont le planteur n'est pas dans Per farmer",
                     column_config={"Ligne OCEAN": st.column_config.NumberColumn("Ligne OCEAN", format="%d"),
                                    **entetes_courts([c for c in vue.columns if c != "Ligne OCEAN"])})
