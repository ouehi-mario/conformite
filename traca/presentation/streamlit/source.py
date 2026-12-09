"""Choix de la source de données OceanTrace, partagé par les pages de suivi.

Le fichier choisi est gardé en mémoire de session : il reste chargé quand on change de page.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import streamlit as st

from traca.application import sources


class LectureImpossible(Exception):
    """Erreur de lecture, affichée hors du panneau « Source des données » (qui peut être replié)."""


@dataclass
class Source:
    reg: pd.DataFrame
    liv: pd.DataFrame
    nom: str
    classeur: bytes | None  # octets du classeur OceanTrace (pour relire la feuille SUIVI), sinon None
    registre_nom: str = ""   # fichier [feuille] du registre
    livraisons_nom: str = "" # fichier(s) de livraison


@st.cache_data(show_spinner="Lecture du classeur…", max_entries=5)
def charger_oceantrace(data: bytes):
    return sources.charger_oceantrace(data)


@st.cache_data(show_spinner="Lecture du registre…", max_entries=5)
def charger_registre(reg_data: bytes, feuille: str | None = None):
    return sources.charger_registre(reg_data, feuille)


@st.cache_data(show_spinner=False, max_entries=20)
def feuilles(data: bytes) -> list[str]:
    return sources.feuilles(data)


@st.cache_data(show_spinner=False, max_entries=50)
def est_un_registre(data: bytes) -> bool:
    return sources.est_un_registre(data)


@st.cache_data(show_spinner="Lecture des fichiers de livraison…", max_entries=5)
def charger_livraisons(liv_files: tuple[tuple[str, bytes], ...]):
    return sources.charger_livraisons(list(liv_files))


@st.cache_data(show_spinner=False, max_entries=10)
def rapprocher(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    return sources.rapprocher(reg, liv)


def _bloc_source(registre_requis: bool, livraisons_requises: bool) -> Source:
    """Affiche le bloc « Source des données » et renvoie les données chargées (ou arrête la page).

    En mode « Fichiers sources » :
      registre_requis=False    -> la page fonctionne sans registre (contrôle « Hors registre » désactivé) ;
      livraisons_requises=False -> la page fonctionne sans fichier de livraison."""
    ss = st.session_state
    if True:
        mode = st.segmented_control("Type de source", ["Classeur OceanTrace", "Fichiers sources"],
                                    default=ss.get("_src_mode", "Classeur OceanTrace"), required=True,
                                    key="src_mode")
        ss["_src_mode"] = mode
        try:
            if mode == "Classeur OceanTrace":
                up = st.file_uploader("Classeur OceanTrace (.xlsm / .xlsx)", type=["xlsm", "xlsx"],
                                      key="src_up_ot")
                if up is not None:
                    ss["src_ot_import"] = (up.name, up.getvalue())
                importe = ss.get("src_ot_import")
                if importe:
                    nom, data = importe
                    with st.container(horizontal=True, vertical_alignment="center"):
                        st.caption(f"Classeur importé : **{nom}**")
                        if st.button("Oublier ce fichier", icon=":material/close:", type="tertiary",
                                     key="src_oublier"):
                            ss.pop("src_ot_import", None)
                            st.rerun()
                else:
                    locaux = sources.classeurs_du_poste()
                    if not locaux:
                        st.info("Importez le classeur OceanTrace (feuilles « Registre » et « Livraison »).")
                        st.stop()
                    options = [str(p) for p in locaux]
                    prec = ss.get("_src_local")
                    choix = st.selectbox("Ou choisir un classeur trouvé sur le poste", options,
                                         index=options.index(prec) if prec in options else 0,
                                         format_func=lambda p: f"{Path(p).name}  ({Path(p).parent})",
                                         key="src_local")
                    ss["_src_local"] = choix
                    nom, data = Path(choix).name, sources.lire_fichier(choix)
                reg, liv = charger_oceantrace(data)
                return Source(reg, liv, nom, data, f"{nom} [Registre]", f"{nom} [Livraison]")

            c1, c2 = st.columns(2)
            reg_label = "Registre" + ("" if registre_requis else " (facultatif)")
            reg_up = c1.file_uploader(reg_label, type=["xlsx", "xlsm"], key="src_up_reg")
            liv_label = "Fichiers de livraison (un par lot)" + ("" if livraisons_requises else " (facultatif)")
            liv_up = c2.file_uploader(liv_label, type=["xlsx", "xlsm"], accept_multiple_files=True,
                                      key="src_up_liv")
            if reg_up is not None:
                ss["src_reg_import"] = (reg_up.name, reg_up.getvalue())
            if liv_up:  # les fichiers importés restent en mémoire quand on change de page
                ss["src_liv_import"] = tuple((f.name, f.getvalue()) for f in liv_up)
            if ss.get("src_liv_import"):
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.caption(f"{len(ss['src_liv_import'])} fichier(s) de livraison importé(s)")
                    if st.button("Retirer les fichiers importés", icon=":material/close:", type="tertiary",
                                 key="src_liv_retirer"):
                        ss.pop("src_liv_import", None)
                        st.rerun()
            dossier = st.text_input("…ou dossier des fichiers de livraison sur le poste (valider avec Entrée)",
                                    value=ss.get("_src_dossier", ""),
                                    placeholder=r"C:\...\SOCAMEA FICHE EXPORT\OCEAN", key="src_dossier")
            ss["_src_dossier"] = dossier
            liv_files = list(ss.get("src_liv_import", ()))
            dossier = dossier.strip().strip('"')
            trouves = sources.livraisons_du_dossier(dossier) if dossier else None
            if trouves is not None:
                liv_files += trouves
                st.caption(f"{len(trouves)} fichier(s) Excel trouvé(s) dans le dossier.")
            elif dossier:
                st.warning("Ce dossier est introuvable.")

            # Un registre déposé dans la case des livraisons ? On le reconnaît et on le déplace.
            mal_places = [(n, d) for n, d in liv_files if est_un_registre(d)]
            if mal_places:
                liv_files = [(n, d) for n, d in liv_files if (n, d) not in mal_places]
                if ss.get("src_reg_import") is None:
                    ss["src_reg_import"] = mal_places[0]
                actuel = ss["src_reg_import"][0]
                if actuel in [n for n, _ in mal_places]:
                    st.info(f"« {actuel} » est un registre, pas un fichier de livraison : "
                            "il est utilisé comme registre.", icon=":material/swap_horiz:")
                autres = [n for n, _ in mal_places if n != actuel]
                if autres:
                    st.warning("Ignoré(s) car ce sont des registres et non des livraisons : "
                               + ", ".join(autres))

            reg_imp = ss.get("src_reg_import")
            feuille = None
            if reg_imp is not None:
                noms = feuilles(reg_imp[1])
                prec = ss.get("_src_reg_sheet", {}).get(reg_imp[0])
                defaut = prec if prec in noms else sources.feuille_registre_par_defaut(noms)
                with st.container(horizontal=True, vertical_alignment="bottom"):
                    feuille = st.selectbox(f"Feuille du registre dans « {reg_imp[0]} »", noms,
                                           index=noms.index(defaut), key="src_reg_sheet")
                ss.setdefault("_src_reg_sheet", {})[reg_imp[0]] = feuille
                with st.container(horizontal=True, vertical_alignment="bottom"):
                    if st.button("Retirer le registre", icon=":material/close:", type="tertiary",
                                 key="src_reg_retirer"):
                        ss.pop("src_reg_import", None)
                        st.rerun()

            manque = []
            if reg_imp is None and registre_requis:
                manque.append("le registre")
            if not liv_files and livraisons_requises:
                manque.append("au moins un fichier de livraison (import ou dossier)")
            if manque:
                st.info("Ajoutez " + " et ".join(manque) + ".")
                st.stop()

            if liv_files:
                liv = charger_livraisons(tuple(liv_files))
                if liv.attrs.get("ignores"):
                    st.warning("Fichiers ignorés : " + ", ".join(liv.attrs["ignores"]))
            else:
                liv = sources.livraisons_vides()
                st.caption("Sans fichier de livraison : les colonnes de livraison restent à 0.")
            if reg_imp is None:
                st.caption("Sans registre : le contrôle « Hors registre » est désactivé.")
                return Source(sources.registre_vide(), liv, f"{len(liv_files)} fichier(s) de livraison", None,
                              "", f"{len(liv_files)} fichier(s)")
            reg = charger_registre(reg_imp[1], feuille)
            nom = f"{reg_imp[0]} [{feuille}]" + (f" + {len(liv_files)} fichier(s) de livraison" if liv_files else "")
            return Source(reg, liv, nom, None, f"{reg_imp[0]} [{feuille}]",
                          f"{len(liv_files)} fichier(s)" if liv_files else "")
        except Exception as exc:  # noqa: BLE001
            raise LectureImpossible(str(exc)) from exc


def _fmt(n, dec=0) -> str:
    return f"{n:,.{dec}f}".replace(",", " ")


def _alertes_codes(liv: pd.DataFrame, sans_code: list[dict]) -> None:
    """Signale les lignes de livraison sans code planteur et les codes corrigés automatiquement."""
    if sans_code:
        poids = sum(s["Poids (kg)"] for s in sans_code)
        with st.expander(f"{len(sans_code)} ligne(s) de livraison sans code planteur ni code plantation "
                         f"({_fmt(poids)} kg) : non comptées", icon=":material/error:"):
            st.caption("Ces livraisons ne peuvent être rattachées à aucun planteur : complétez le "
                       "Farmer_ID ou le Farm_ID dans le fichier de livraison.")
            st.dataframe(pd.DataFrame(sans_code), hide_index=True, column_config={
                "Date": st.column_config.DateColumn(format="DD/MM/YYYY"),
                "Poids (kg)": st.column_config.NumberColumn(format="%.0f")})
    deduits = liv[liv["code_deduit"]] if "code_deduit" in liv else liv.iloc[0:0]
    corriges = liv[liv["code_rapproche"] != ""] if "code_rapproche" in liv else liv.iloc[0:0]
    if len(deduits) or len(corriges):
        titre = []
        if len(deduits):
            titre.append(f"{len(deduits)} ligne(s) sans Farmer_ID : code déduit de la plantation")
        if len(corriges):
            titre.append(f"{corriges['farmer_id'].nunique()} code(s) planteur écrit(s) autrement "
                         "que dans le registre : rapprochés")
        with st.expander(" · ".join(titre), icon=":material/build:"):
            st.caption("Rapprochement automatique : même code à un espace, un tiret ou un zéro de tête près "
                       "(ex. « YEYAFT 0451 » → YEYAFT451). Corrigez la saisie dans les fichiers de livraison.")
            detail = pd.concat([
                deduits.assign(Cas="Farmer_ID vide → déduit du Farm_ID"),
                corriges.assign(Cas="Code écrit autrement → code du registre"),
            ])
            st.dataframe(pd.DataFrame({
                "Cas": detail["Cas"], "Écrit dans la livraison": detail["farmer_id_brut"],
                "Code plantation": detail["farm_id_brut"], "Code retenu": detail["farmer_id"],
                "Lot": detail["lot"], "Poids (kg)": detail["poids"], "Fichier": detail["fichier"]}),
                hide_index=True, column_config={"Poids (kg)": st.column_config.NumberColumn(format="%.0f")})


def choisir_source(registre_requis: bool = True, livraisons_requises: bool = True) -> Source:
    """Bloc « Source des données » commun à toutes les pages + résumé des données utilisées.

    Les fichiers chargés sur une page (registre, feuille choisie, livraisons) sont gardés en session :
    toutes les pages (Suivi, SUIVI TRACA, Registre, Livraisons) utilisent les mêmes données."""
    ss = st.session_state
    deja = ss.get("src_resume")
    incomplet = False
    if ss.get("_src_mode", "Classeur OceanTrace") == "Fichiers sources":
        a_livraisons = bool(ss.get("src_liv_import")) or bool(str(ss.get("_src_dossier") or "").strip())
        incomplet = ((registre_requis and not ss.get("src_reg_import"))
                     or (livraisons_requises and not a_livraisons))
    titre = "Source des données" + (f" · {deja}" if deja and not incomplet else "")
    try:
        with st.expander(titre, expanded=(not deja) or incomplet, icon=":material/folder_open:"):
            src = _bloc_source(registre_requis, livraisons_requises)
    except LectureImpossible as exc:
        st.error(f"{exc} — ouvrez « Source des données » ci-dessus pour corriger.",
                 title="Lecture impossible")
        st.stop()

    sans_code = list(src.liv.attrs.get("sans_code", []))
    src.liv = rapprocher(src.reg, src.liv)
    src.liv.attrs["sans_code"] = sans_code
    reg, liv = src.reg, src.liv
    _alertes_codes(liv, sans_code)
    morceaux = []
    if len(reg):
        morceaux.append(f"**Registre** : {src.registre_nom} · {_fmt(reg['code'].nunique())} planteurs")
    else:
        morceaux.append("**Registre** : aucun")
    if len(liv):
        periode = ""
        if liv["date"].notna().any():
            periode = f" · {liv['date'].min():%d/%m/%Y} → {liv['date'].max():%d/%m/%Y}"
        morceaux.append(f"**Livraisons** : {src.livraisons_nom} · {_fmt(len(liv))} lignes · "
                        f"{_fmt(liv['poids'].sum())} kg · {liv['lot'].nunique()} lot(s){periode}")
    else:
        morceaux.append("**Livraisons** : aucune")
    st.caption("Données utilisées — " + "  |  ".join(morceaux))
    ss["src_resume"] = (src.registre_nom or "sans registre") + (
        f" + {src.livraisons_nom} de livraison" if src.livraisons_nom else "")
    return src
