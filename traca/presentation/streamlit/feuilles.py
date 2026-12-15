"""Composants communs : choix d'un fichier gardé en session, et affichage de feuilles Excel
restituées sans modification (pages Registre RA (GMR), Registre Fairtrade…)."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import pandas as pd
import streamlit as st

from traca.presentation.streamlit import habillage as hb
from traca.presentation.streamlit.format import fmt

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def echapper(texte: str) -> str:
    """Texte du fichier affiché tel quel (les * et _ ne deviennent pas de la mise en forme)."""
    return texte.replace("\\", "\\\\").replace("*", "\\*").replace("_", "\\_")


def pour_affichage(df: pd.DataFrame) -> pd.DataFrame:
    """Affichage seulement : une colonne qui a des cellules vides ou qui mêle texte et nombres est montrée
    en texte, cellules vides affichées vides (et non « None ») ; sinon le tableau ne pourrait pas l'afficher.
    Les valeurs du fichier ne changent pas."""
    out = df.copy()
    for col in out.columns:
        if out[col].dtype != object:
            continue
        vide = out[col].isna()
        types = {type(v) for v in out[col][~vide]}
        if vide.any() or len(types) > 1:
            out[col] = [("" if v else (x if isinstance(x, str) else str(x))) for x, v in zip(out[col], vide)]
    return out


def entetes_courts(colonnes, longueur: int = 40) -> dict:
    """column_config : en-tête réduit à sa première ligne (coupée à `longueur` caractères), libellé
    complet en infobulle."""
    config = {}
    for c in colonnes:
        complet = " ".join(str(c).split())
        court = str(c).strip().splitlines()[0].strip() if str(c).strip() else str(c)
        if len(court) > longueur:
            court = court[:longueur - 1].rstrip() + "…"
        if court != complet:
            config[c] = st.column_config.Column(court, help=complet)
    return config


AUCUN = "— Ne pas utiliser —"


def noms_courts(chemins: list[str]):
    """format_func d'une liste de fichiers du poste : le nom seul (jamais le chemin complet, qui expose le
    nom d'utilisateur) ; si deux fichiers ont le même nom, le dossier qui les contient est ajouté."""
    noms = [Path(c).name for c in chemins]

    def court(c: str) -> str:
        if c == AUCUN:
            return c
        nom = Path(c).name
        return f"{nom}  (dossier {Path(c).parent.name})" if noms.count(nom) > 1 else nom
    return court


def choisir_fichier(cle: str, titre: str, libelle: str, fichiers_du_poste: Callable[[], list[Path]],
                    aide_vide: str, facultatif: bool = False) -> tuple[str, bytes] | None:
    """Import ou fichier trouvé sur le poste ; gardé dans st.session_state[f"{cle}_source"] = (nom, octets)
    pour les autres pages et les traitements ultérieurs. Sans fichier : arrête la page, ou renvoie None si
    `facultatif` (la liste des fichiers du poste propose alors aussi « Ne pas utiliser »)."""
    ss = st.session_state
    source, importe, local = f"{cle}_source", f"_{cle}_importe", f"_{cle}_local"
    # choix courant de la liste (valeur du widget, déjà à jour au début du rerun qui suit un changement)
    choisi = None if ss.get(importe) else ss.get(f"{cle}_local", ss.get(local))
    non_utilise = facultatif and choisi == AUCUN
    nom_choisi = Path(choisi).name if choisi and choisi != AUCUN else (ss[source][0] if ss.get(source) else "")
    entete = " · non utilisé" if non_utilise else (f" · {nom_choisi}" if nom_choisi else "")
    with st.expander(titre + entete, expanded=not ss.get(source) and not non_utilise,
                     icon=":material/folder_open:"):
        # la clé de l'import change quand on « oublie » le fichier : l'import repart vide (sinon il
        # garderait le fichier et le remettrait au rerun suivant)
        n = ss.get(f"_{cle}_up_n", 0)
        up = st.file_uploader(libelle, type=["xlsx", "xlsm"], key=f"{cle}_up_{n}")
        if up is not None and ss.get(source) != (up.name, up.getvalue()):
            ss[source] = (up.name, up.getvalue())
            ss[importe] = True
            st.rerun()  # titre du panneau à jour avec le nouveau fichier
        if ss.get(importe):
            if st.button("Oublier ce fichier importé", icon=":material/close:", type="tertiary", key=f"{cle}_oublier"):
                ss.pop(source, None)
                ss.pop(importe, None)
                ss[f"_{cle}_up_n"] = n + 1
                st.rerun()
        else:
            locaux = fichiers_du_poste()
            options = ([AUCUN] if facultatif else []) + [str(p) for p in locaux]
            if locaux:
                prec = ss.get(local)
                choix = st.selectbox("Ou choisir un fichier trouvé sur le poste", options,
                                     index=options.index(prec) if prec in options else (1 if facultatif else 0),
                                     format_func=noms_courts(options),
                                     key=f"{cle}_local")
                ss[local] = choix
                if choix == AUCUN:
                    ss.pop(source, None)
                else:
                    ss[source] = (Path(choix).name, Path(choix).read_bytes())
    if not ss.get(source):
        if facultatif:
            return None
        st.info(aide_vide, icon=":material/upload_file:")
        st.stop()
    return ss[source]


def afficher_feuilles(feuilles: list, nom_fichier: str, cle: str, exporter: Callable[[], bytes],
                      libelle_export: str, nom_export: str) -> None:
    """Un onglet par feuille : tableau d'origine (index = ligne Excel), recherche, lignes au-dessus
    de l'en-tête, et bouton de téléchargement des feuilles d'origine."""
    noms = ", ".join(f"« {f.titre} »" for f in feuilles)
    with st.container(key=f"carte-{cle}-origine"):
        hb.entete_carte("Feuilles d'origine", f"{nom_fichier} · {noms} restitués sans modification : en-têtes, "
                        "colonnes et valeurs du fichier ; « Ligne » = numéro de ligne dans Excel")
        q = st.text_input("Rechercher dans les feuilles (n'importe quelle cellule)", key=f"{cle}_q_orig")
        for onglet, f in zip(st.tabs([f.titre for f in feuilles]), feuilles):
            with onglet:
                t = f.tableau
                if q:
                    t = t[t.apply(lambda r: r.astype("string").str.contains(q, case=False, regex=False)
                                  .fillna(False).any(), axis=1)]
                if f.groupes:
                    with st.expander(f"Groupes de colonnes ({len(f.groupes)}, ligne {f.ligne_entete - 1})",
                                     icon=":material/view_column:"):
                        st.markdown("\n".join(f"- **{echapper(g)}** : à partir de « {echapper(c.splitlines()[0][:40])} »"
                                              for c, g in f.groupes.items()))
                elif len(f.au_dessus):
                    with st.expander(f"Lignes au-dessus de l'en-tête (lignes 1 à {f.ligne_entete - 1})",
                                     icon=":material/vertical_align_top:"):
                        st.dataframe(pour_affichage(f.au_dessus), alt=f"Lignes au-dessus de l'en-tête de {f.titre}")
                st.dataframe(pour_affichage(t), height=560, alt=f"Onglet {f.titre} sans modification",
                             column_config=entetes_courts(t.columns))
                st.caption(f"{fmt(len(t))} ligne(s) sur {fmt(len(f.tableau))} · {t.shape[1]} colonne(s) · "
                           f"en-tête en ligne {f.ligne_entete} de l'onglet « {f.titre} »")
        st.download_button(libelle_export, exporter, nom_export, mime=XLSX, type="primary",
                           icon=":material/download:", on_click="ignore", key=f"{cle}_export_origine",
                           help="Copie exacte des onglets (valeurs, formules, mise en forme, validations) ; "
                                "les autres onglets éventuels sont retirés.")
