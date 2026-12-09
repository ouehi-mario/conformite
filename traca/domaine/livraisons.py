"""Lignes de livraison : mise en forme, codes manquants, rapprochement des codes avec le registre."""

from __future__ import annotations

from collections import defaultdict

import pandas as pd

from traca.domaine.codes import _code_planteur_de_plantation, _texte, cle_code, clean_code
from traca.domaine.colonnes import LIV_COLS, _rename
from traca.domaine.controle_registre import AU_REGISTRE, HORS_REGISTRE, SANS_REGISTRE


def prepare_livraison(df: pd.DataFrame) -> pd.DataFrame:
    """Lignes de livraison normalisées.

    Code planteur vide : il est déduit du code plantation (SOCA-0928-P1 -> SOCA-0928), colonne
    « code_deduit » = True. Sans code planteur ni code plantation, la ligne ne peut pas être
    rattachée à un planteur : elle est retirée mais listée dans liv.attrs["sans_code"] (si poids > 0)."""
    liv = _rename(df, LIV_COLS)
    liv["farmer_id_brut"] = liv["farmer_id"].map(_texte)  # codes tels qu'écrits dans les livraisons
    liv["farm_id_brut"] = liv["farm_id"].map(_texte)
    liv["farmer_id"] = liv["farmer_id"].map(clean_code)
    liv["farm_id"] = liv["farm_id"].map(clean_code)
    liv["code_deduit"] = (liv["farmer_id"] == "") & (liv["farm_id"] != "")
    liv.loc[liv["code_deduit"], "farmer_id"] = liv.loc[liv["code_deduit"], "farm_id"].map(
        _code_planteur_de_plantation)
    sans = liv[liv["farmer_id"] == ""]
    poids_sans = pd.to_numeric(sans["poids"], errors="coerce").fillna(0)
    sans = sans[poids_sans > 0]
    sans_code = [{"Fichier": _texte(r["fichier"]), "Lot": _texte(r["lot"]),
                  "Date": pd.to_datetime(r["date"], errors="coerce"),
                  "Coopérative": _texte(r["coop"]), "Poids (kg)": float(p)}
                 for (_, r), p in zip(sans.iterrows(), poids_sans[poids_sans > 0])]
    liv = liv[liv["farmer_id"] != ""].copy()
    liv["code_rapproche"] = ""  # rempli par rapprocher_codes : code livré d'origine, si corrigé
    liv["poids"] = pd.to_numeric(liv["poids"], errors="coerce").fillna(0)
    liv["sacs"] = pd.to_numeric(liv["sacs"], errors="coerce")
    calc = pd.to_numeric(liv["sacs_calcule"], errors="coerce")
    liv["sacs"] = liv["sacs"].where(liv["sacs"] > 0, calc)  # « Nb Sacs » vide ou 0 -> nombre calculé
    liv["date"] = pd.to_datetime(liv["date"], errors="coerce")
    liv["lot"] = liv["lot"].astype("string").str.strip()
    liv["coop_brute"] = liv["coop"].astype("string").str.strip()
    liv["exportateur_brut"] = liv["exportateur"].astype("string").str.strip()
    liv = liv.reset_index(drop=True)
    liv.attrs["sans_code"] = sans_code
    return liv


def rapprocher_codes(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Codes livrés absents du registre mais identiques à un code du registre à un espace, un tiret
    ou un zéro près : remplacés par le code du registre (et le préfixe du code plantation aussi).
    Le code d'origine est gardé dans « code_rapproche » (et « farmer_id_brut »).
    Si la clé correspond à plusieurs codes du registre, rien n'est remplacé (cas ambigu)."""
    liv = liv.copy()
    if "code_rapproche" not in liv:
        liv["code_rapproche"] = ""
    if reg.empty or liv.empty:
        return liv
    codes_reg = set(reg["code"])
    par_cle: dict[str, set] = defaultdict(set)
    for c in codes_reg:
        par_cle[cle_code(c)].add(c)
    remplace = {}
    for c in set(liv["farmer_id"]) - codes_reg:
        cands = par_cle.get(cle_code(c), set())
        if len(cands) == 1:
            remplace[c] = next(iter(cands))
    if not remplace:
        return liv
    m = liv["farmer_id"].isin(remplace)
    anciens = liv.loc[m, "farmer_id"]
    nouveaux = anciens.map(remplace)

    def _farm(farm: str, ancien: str, nouveau: str) -> str:
        base = farm.rsplit("-", 1)[0] if "-" in farm else farm
        return nouveau + farm[len(base):] if base and cle_code(base) == cle_code(ancien) else farm

    liv.loc[m, "farm_id"] = [_farm(f, a, n) for f, a, n in zip(liv.loc[m, "farm_id"], anciens, nouveaux)]
    liv.loc[m, "code_rapproche"] = anciens
    liv.loc[m, "farmer_id"] = nouveaux
    return liv


def lignes_avec_controles(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Colonnes de la feuille Livraison + contrôles ligne par ligne."""
    en_registre = set(reg["code"])
    df = pd.DataFrame({
        "Source.Name": liv["fichier"],
        "Cooperative Name": liv["coop"],
        "Export lot N°/Connaissement": liv["lot"],
        "Date of purchase from cooperative": liv["date"],
        "Certification": liv["certification"],
        "Farmer_ID": liv["farmer_id"],
        "Farmer_ID (fiche)": liv["farmer_id_brut"],
        "Farm_ID": liv["farm_id"],
        "Au registre": (liv["farmer_id"].isin(en_registre).map({True: AU_REGISTRE, False: HORS_REGISTRE})
                        if en_registre else SANS_REGISTRE),
        "Net Weight (KG)": liv["poids"],
        "Nb Sacs": liv["sacs"],
        "Exporter": liv["exportateur"],
    })
    df["Lot"] = df["Export lot N°/Connaissement"].astype(str)
    controles = pd.Series("", index=df.index)
    if en_registre:  # contrôle possible seulement si un registre est chargé
        hors = ~df["Farmer_ID"].isin(en_registre)
        controles[hors] += "Hors registre, "
    incoh = (df["Farm_ID"] != "") & ~pd.Series(
        [f.startswith(p + "-") for f, p in zip(df["Farm_ID"], df["Farmer_ID"])], index=df.index)
    controles[incoh] += "Farm_ID ≠ planteur, "
    dup = df.duplicated(subset=["Lot", "Date of purchase from cooperative", "Farmer_ID", "Farm_ID",
                                "Net Weight (KG)"], keep=False)
    controles[dup] += "Doublon exact, "
    controles[df["Net Weight (KG)"] <= 0] += "Poids nul, "
    if "code_deduit" in liv:
        controles[liv["code_deduit"].to_numpy()] += "Farmer_ID vide (déduit du Farm_ID), "
    if "code_rapproche" in liv:
        corr = (liv["code_rapproche"] != "").to_numpy()
        controles[corr] += ("Code corrigé : « " + liv.loc[corr, "farmer_id_brut"].to_numpy()
                            + " » → registre, ")
    df["Contrôle"] = controles.str.rstrip(", ")
    return df
