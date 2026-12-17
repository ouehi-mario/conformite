"""Choix de la source de données OceanTrace, partagé par les pages de suivi.

Le fichier choisi est gardé en mémoire de session : il reste chargé quand on change de page.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import streamlit as st

from traca.application import sources
from traca.presentation.streamlit import ui
from traca.presentation.streamlit.format import fmt
from traca.presentation.streamlit.feuilles import noms_courts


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
    plantations: dict = field(default_factory=dict)  # « Per farm » du registre : clé plantation → planteur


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


@st.cache_data(show_spinner=False, max_entries=5)
def plantations_du_registre(reg_data: bytes) -> dict[str, str]:
    return sources.plantations_du_registre(reg_data)


@st.cache_data(show_spinner=False, max_entries=10)
def attribuer(liv: pd.DataFrame, plantations: dict[str, str]) -> pd.DataFrame:
    return sources.attribuer(liv, plantations)


@st.cache_data(show_spinner=False, max_entries=10)
def rapprocher(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    return sources.rapprocher(reg, liv)


def _cle_up(nom: str) -> str:
    """Clé d'un import de fichier. Elle change à chaque « Oublier / Retirer » : l'import repart vide,
    sinon il garderait le fichier et le remettrait au rerun suivant."""
    return f"{nom}_{st.session_state.get(f'_{nom}_n', 0)}"


def _vider_up(nom: str) -> None:
    st.session_state[f"_{nom}_n"] = st.session_state.get(f"_{nom}_n", 0) + 1


# Registres OCEAN déjà chargés sur les pages « Conformité » et « Compléter le registre »
REGISTRES_PARTAGES = {"conf_ocean_source": "Registre OCEAN (page Conformité)",
                      "compl_registre_source": "Registre à compléter / fichier propre (page Compléter)"}
IMPORTE = "Fichier importé ci-dessus"
AUCUN_REG = "— Aucun registre —"


def _registre_choisi(registre_requis: bool) -> tuple[str, bytes] | None:
    """Registre : fichier importé, ou registre OCEAN déjà chargé sur une autre page."""
    ss = st.session_state
    partages = {f"{lib} : {ss[k][0]}": ss[k] for k, lib in REGISTRES_PARTAGES.items() if ss.get(k)}
    options = ([IMPORTE] if ss.get("src_reg_import") else []) + list(partages)
    if not options:
        return None
    if not registre_requis:
        options.append(AUCUN_REG)
    prec = ss.get("_src_reg_choix")
    choix = st.selectbox("Registre utilisé", options, index=options.index(prec) if prec in options else 0,
                         key="src_reg_choix",
                         help="Le registre OCEAN chargé sur la page Conformité (ou son fichier propre) peut "
                              "servir directement : onglet « Per farmer », en-têtes français ou anglais.")
    ss["_src_reg_choix"] = choix
    if choix == IMPORTE:
        return ss["src_reg_import"]
    return partages.get(choix)


def _bloc_source(registre_requis: bool, livraisons_requises: bool) -> Source:
    """Affiche le bloc « Source des données » et renvoie les données chargées (ou arrête la page).

    En mode « Fichiers sources » :
      registre_requis=False    -> la page fonctionne sans registre (contrôle « Hors registre » désactivé) ;
      livraisons_requises=False -> la page fonctionne sans fichier de livraison."""
    ss = st.session_state
    mode = st.segmented_control("Type de source", ["Fichiers sources", "Classeur OceanTrace"],
                                default=ss.get("_src_mode", "Fichiers sources"), required=True,
                                key="src_mode")
    ss["_src_mode"] = mode
    try:
        if mode == "Classeur OceanTrace":
            up = st.file_uploader("Classeur OceanTrace (.xlsm / .xlsx)", type=["xlsm", "xlsx"],
                                  key=_cle_up("src_up_ot"))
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
                        _vider_up("src_up_ot")
                        st.rerun()
            else:
                locaux = sources.classeurs_du_poste()
                if not locaux:
                    st.info("Importez le classeur OceanTrace (feuilles « Registre » et « Livraison »).",
                            icon=":material/upload_file:")
                    st.stop()
                options = [str(p) for p in locaux]
                prec = ss.get("_src_local")
                choix = st.selectbox("Ou choisir un classeur trouvé sur le poste", options,
                                     index=options.index(prec) if prec in options else 0,
                                     format_func=noms_courts(options),
                                     key="src_local")
                ss["_src_local"] = choix
                nom, data = Path(choix).name, sources.lire_fichier(choix)
            reg, liv = charger_oceantrace(data)
            return Source(reg, liv, nom, data, f"{nom} [Registre]", f"{nom} [Livraison]")

        c1, c2 = st.columns(2)
        reg_label = "Registre OCEAN" + ("" if registre_requis else " (facultatif)")
        reg_up = c1.file_uploader(reg_label, type=["xlsx", "xlsm"], key=_cle_up("src_up_reg"),
                                  help="Registre OCEAN (onglet « Per farmer », ou son fichier propre), ou "
                                       "registre « par planteur ».")
        liv_label = "Fichiers de livraison (un par lot, ou fichier compilé)" + (
            "" if livraisons_requises else " (facultatif)")
        liv_up = c2.file_uploader(liv_label, type=["xlsx", "xlsm"], accept_multiple_files=True,
                                  key=_cle_up("src_up_liv"))
        if reg_up is not None:
            ss["src_reg_import"] = (reg_up.name, reg_up.getvalue())
            ss["_src_reg_choix"] = IMPORTE
        if liv_up:  # les fichiers importés restent en mémoire quand on change de page
            importes = tuple((f.name, f.getvalue()) for f in liv_up)
            # Un registre déposé dans la case des livraisons : il devient le registre (s'il n'y en a pas)
            registres = [(n, d) for n, d in importes if est_un_registre(d)]
            if registres and ss.get("src_reg_import") is None:
                ss["src_reg_import"] = registres[0]
                ss["_src_reg_choix"] = IMPORTE
                st.toast(f"« {registres[0][0]} » est un registre, pas un fichier de livraison : il est utilisé "
                         "comme registre.", icon=":material/swap_horiz:")
            if registres:
                autres = [n for n, _ in registres if n != ss["src_reg_import"][0]]
                if autres:
                    st.warning("Ignoré(s) car ce sont des registres et non des livraisons : " + ", ".join(autres))
            nouveaux = [f for f in importes if f not in registres]
            gardes = [f for f in ss.get("src_liv_import", ()) if f[0] not in {n for n, _ in nouveaux}]
            ss["src_liv_import"] = tuple(gardes + nouveaux)  # ajoutés aux fichiers déjà importés
            _vider_up("src_up_liv")  # fichiers gardés en session : l'import repart vide
            st.rerun()
        if ss.get("src_liv_import"):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.caption(f"{len(ss['src_liv_import'])} fichier(s) de livraison importé(s) : "
                           + ", ".join(n for n, _ in ss["src_liv_import"]))
                if st.button("Retirer les fichiers importés", icon=":material/close:", type="tertiary",
                             key="src_liv_retirer"):
                    ss.pop("src_liv_import", None)
                    st.rerun()
        if sources.poste_local():  # dossier du poste : en local seulement (pas sur Streamlit Cloud)
            dossier = st.text_input("…ou dossier des fichiers de livraison sur le poste (valider avec Entrée)",
                                    value=ss.get("_src_dossier", ""),
                                    placeholder=r"C:\...\SOCAMEA FICHE EXPORT\OCEAN", key="src_dossier")
        else:
            dossier = ""
        ss["_src_dossier"] = dossier
        liv_files = list(ss.get("src_liv_import", ()))
        dossier = dossier.strip().strip('"')
        trouves = sources.livraisons_du_dossier(dossier) if dossier else None
        if trouves is not None:
            trouves = [(n, d) for n, d in trouves if not est_un_registre(d)]
            liv_files += trouves
            st.caption(f"{len(trouves)} fichier(s) Excel (hors registres) trouvé(s) dans le dossier.")
        elif dossier:
            st.warning("Ce dossier est introuvable.")

        reg_imp = _registre_choisi(registre_requis)
        feuille = None
        if reg_imp is not None:
            noms = feuilles(reg_imp[1])
            prec = ss.get("_src_reg_sheet", {}).get(reg_imp[0])
            defaut = prec if prec in noms else sources.feuille_registre_par_defaut(noms)
            with st.container(horizontal=True, vertical_alignment="bottom"):
                feuille = st.selectbox(f"Feuille du registre dans « {reg_imp[0]} »", noms,
                                       index=noms.index(defaut), key="src_reg_sheet")
                if ss.get("src_reg_import") and ss.get("_src_reg_choix") == IMPORTE:
                    if st.button("Retirer le registre importé", icon=":material/close:", type="tertiary",
                                 key="src_reg_retirer"):
                        ss.pop("src_reg_import", None)
                        _vider_up("src_up_reg")
                        st.rerun()
            ss.setdefault("_src_reg_sheet", {})[reg_imp[0]] = feuille

        manque = []
        if reg_imp is None and registre_requis:
            manque.append("le registre OCEAN")
        if not liv_files and livraisons_requises:
            manque.append("au moins un fichier de livraison (import ou dossier)")
        if manque:
            st.info("Ajoutez " + " et ".join(manque) + ".")
            st.stop()

        if liv_files:
            liv = charger_livraisons(tuple(liv_files))
            if liv.attrs.get("ignores"):
                st.warning("Fichiers ignorés : " + " ; ".join(liv.attrs["ignores"]))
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
                      f"{len(liv_files)} fichier(s)" if liv_files else "",
                      plantations_du_registre(reg_imp[1]))
    except Exception as exc:  # noqa: BLE001 - st.stop / st.rerun ne sont pas des Exception : ils passent
        raise LectureImpossible(str(exc)) from exc


_fmt = fmt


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
    per_farm = liv[liv["code_per_farm"] != ""] if "code_per_farm" in liv else liv.iloc[0:0]
    if len(per_farm):
        with st.expander(f"{len(per_farm)} ligne(s) de livraison attribuée(s) au planteur de leur code plantation "
                         f"dans « Per farm » ({per_farm['code_per_farm'].nunique()} Farmer_ID livré(s) corrigé(s))",
                         icon=":material/swap_horiz:"):
            st.caption("Le planteur d'une livraison est celui que l'onglet « Per farm » du registre chargé donne pour "
                       "son code plantation (Farm_ID). Le Farmer_ID écrit dans la livraison reste visible ci-dessous "
                       "et dans « CODE PLANTEUR LIVRAISON ».")
            st.dataframe(pd.DataFrame({
                "Farmer_ID livré": per_farm["farmer_id_brut"], "Code plantation": per_farm["farm_id_brut"],
                "Planteur dans Per farm": per_farm["farmer_id"], "Lot": per_farm["lot"],
                "Poids (kg)": per_farm["poids"], "Fichier": per_farm["fichier"]}),
                hide_index=True, column_config={"Poids (kg)": st.column_config.NumberColumn(format="%.0f")})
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


# Exemple (fictif) d'un fichier de livraison au format OCEAN, montré sur l'écran d'accueil.
EXEMPLE_LIVRAISON = pd.DataFrame({
    "Export lot N°/Connaissement": ["LOT-001", "LOT-001", "LOT-002"],
    "Date of purchase from cooperative": ["08/09/2026", "08/09/2026", "15/09/2026"],
    "Farmer_ID": ["COOP-0001", "COOP-0002", "COOP-0001"],
    "Farm_ID": ["COOP-0001-P1", "COOP-0002-P1", "COOP-0001-P2"],
    "Net Weight (KG)": [640, 320, 512],
    "Nb Sacs": [10, 5, 8],
    "Exporter": ["EXPORTATEUR A", "EXPORTATEUR A", "EXPORTATEUR B"],
})


@dataclass
class Accueil:
    """Écran d'accueil d'une page tant que ses fichiers ne sont pas chargés."""
    titre: str
    montre: list[str]  # ce que la page affichera une fois les fichiers chargés


def _ecran_accueil(accueil: Accueil, registre_requis: bool, livraisons_requises: bool) -> None:
    """Ce que la page va montrer, les fichiers à charger et un exemple de fichier de livraison."""
    with ui.carte("accueil", accueil.titre, "Chargez vos fichiers dans « Source des données » ci-dessous "
                                            "pour commencer"):
        gauche, droite = st.columns([2, 3], gap="large")
        with gauche:
            st.markdown("**Cette page vous montrera :**\n" + "\n".join(f"- {m}" for m in accueil.montre))
            etapes = [("Registre OCEAN" + ("" if registre_requis else " (facultatif)"),
                       "onglet « Per farmer » (ou le registre déjà chargé sur la page Conformité)."),
                      ("Fichiers de livraison" + ("" if livraisons_requises else " (facultatif)"),
                       "un fichier par lot ou un fichier compilé, ou le dossier qui les contient.")]
            st.markdown("**À charger :**\n" + "\n".join(f"{i}. **{t}** : {d}" for i, (t, d) in enumerate(etapes, 1)))
        with droite:
            st.markdown("**Exemple de fichier de livraison attendu**")
            st.dataframe(EXEMPLE_LIVRAISON, hide_index=True, alt="Exemple fictif de fichier de livraison",
                         column_config={"Net Weight (KG)": st.column_config.NumberColumn(format="%d")})
            st.caption("Format OCEAN (tableau « Tableau1 ») ou fiche livraison en français : Code Planteur, Code "
                       "Plantation, Poids Net (kg), N° du lot, Date de livraison. Toutes les feuilles du classeur "
                       "sont lues ; l'en-tête peut être dans les 10 premières lignes. Données ci-dessus fictives.")


def choisir_source(registre_requis: bool = True, livraisons_requises: bool = True,
                   accueil: Accueil | None = None) -> Source:
    """Bloc « Source des données » commun à toutes les pages + résumé des données utilisées.

    Les fichiers chargés sur une page (registre, feuille choisie, livraisons) sont gardés en session :
    toutes les pages (Livraisons, Contrôle registre, SUIVI TRACA, Registre) utilisent les mêmes données."""
    ss = st.session_state
    deja = ss.get("src_resume")
    incomplet = False
    if ss.get("_src_mode", "Fichiers sources") == "Fichiers sources":
        a_livraisons = bool(ss.get("src_liv_import")) or bool(str(ss.get("_src_dossier") or "").strip())
        a_registre = bool(ss.get("src_reg_import")) or any(ss.get(k) for k in REGISTRES_PARTAGES)
        incomplet = ((registre_requis and not a_registre) or (livraisons_requises and not a_livraisons))
    titre = "Source des données" + (f" · {deja}" if deja and not incomplet else "")
    if incomplet and accueil is not None:
        _ecran_accueil(accueil, registre_requis, livraisons_requises)
    try:
        with st.expander(titre, expanded=(not deja) or incomplet, icon=":material/folder_open:"):
            src = _bloc_source(registre_requis, livraisons_requises)
    except LectureImpossible as exc:
        st.error(f"{exc} — ouvrez « Source des données » ci-dessus pour corriger.",
                 title="Lecture impossible")
        st.stop()

    sans_code = list(src.liv.attrs.get("sans_code", []))
    # 1. planteur = celui du code plantation dans « Per farm » du registre ; 2. codes écrits autrement
    src.liv = rapprocher(src.reg, attribuer(src.liv, src.plantations))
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
    ss["src_donnees"] = src  # pour la synthèse de la page d'accueil
    ss["src_resume"] = (src.registre_nom or "sans registre") + (
        f" + {src.livraisons_nom} de livraison" if src.livraisons_nom else "")
    return src
