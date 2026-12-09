"""Registre des planteurs : mise en forme (une ligne par planteur) et contrôles de saisie."""

from __future__ import annotations

import pandas as pd

from traca.domaine.codes import _norm_header, _texte, clean_code, normalize_label
from traca.domaine.colonnes import CODES_PLANTATION, REG_COLS, _rename

RDT_MIN, RDT_MAX = 200, 2000  # plage « plausible » du rendement moyen (kg/ha)


def _est_par_plantation(raw: pd.DataFrame) -> bool:
    """Une ligne par plantation (ex. feuille « Per farm ») : il faut regrouper par producteur."""
    return bool({_norm_header(c) for c in raw.columns} & CODES_PLANTATION)


def _agreger_plantations(raw: pd.DataFrame) -> pd.DataFrame:
    """Registre « par plantation » -> une ligne par producteur (surfaces et estimations additionnées)."""
    reg = _rename(raw, REG_COLS)
    reg = reg[reg["code"].map(clean_code) != ""].copy()
    reg["_cle"] = reg["code"].map(clean_code)
    for c in ("aire", "estimation", "rdt_moyen"):
        reg[c] = pd.to_numeric(reg[c], errors="coerce")
    reg["estimation"] = reg["estimation"].fillna(reg["aire"] * reg["rdt_moyen"])

    def _dominant(s):
        s = s.dropna()
        return s.mode().iloc[0] if len(s) else pd.NA

    g = reg.groupby("_cle", sort=False)
    out = pd.DataFrame({
        "Code planteur": g["code"].first(),
        "Producteur": g["nom"].first(),
        "Aire total (ha)": g["aire"].sum(min_count=1),
        "Genre": g["genre"].agg(_dominant),
        "Section": g["section"].agg(_dominant),
        "#plantations": g.size(),
        "Estimation (Kg)": g["estimation"].sum(min_count=1),
    })
    out["Rendement moyen (kg/ha)"] = out["Estimation (Kg)"] / out["Aire total (ha)"].where(out["Aire total (ha)"] > 0)
    return out.reset_index(drop=True)


def prepare_registre(df: pd.DataFrame) -> pd.DataFrame:
    reg = _rename(df, REG_COLS)
    reg["code_brut"] = reg["code"].map(_texte)   # code tel qu'écrit dans le registre
    reg["code"] = reg["code"].map(clean_code)    # code normalisé, pour les rapprochements
    reg = reg[reg["code"] != ""].copy()
    for c in ("aire", "rdt_moyen", "estimation", "rdt_max", "estimation_max", "nb_plantations"):
        reg[c] = pd.to_numeric(reg[c], errors="coerce")
    reg["section_brute"] = reg["section"].astype("string").str.strip()
    reg["section"] = reg["section"].map(normalize_label)
    reg["nom"] = reg["nom"].astype("string").str.strip()
    # Estimations recalculées si absentes
    reg["estimation"] = reg["estimation"].fillna(reg["aire"] * reg["rdt_moyen"])
    reg["estimation_max"] = reg["estimation_max"].fillna(reg["aire"] * reg["rdt_max"])
    return reg.reset_index(drop=True)


def registre_avec_controles(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Colonnes de la feuille Registre + contrôles et livraisons."""
    livre = liv.groupby("farmer_id")["poids"].sum()
    df = pd.DataFrame({
        "Code planteur": reg["code"],
        "Producteur": reg["nom"],
        "production_est_max": reg["aire"] * reg["rdt_moyen"].fillna(0),
        "Aire total (ha)": reg["aire"],
        "Genre": reg["genre"],
        "Section": reg["section_brute"],
        "Section harmonisée": reg["section"],
        "#plantations": reg["nb_plantations"],
        "Rendement moyen (kg/ha)": reg["rdt_moyen"],
        "Estimation (Kg)": reg["estimation"],
        "Rendement Maximum (Kg/Ha)": reg["rdt_max"],
        "Estimation  Maximum (Kg)": reg["estimation_max"],
    })
    df["Livré (kg)"] = df["Code planteur"].map(livre).fillna(0)

    a_estimation_max = df["Estimation  Maximum (Kg)"].notna().any()

    def controle(r):
        pb = []
        if pd.isna(r["Rendement moyen (kg/ha)"]):
            pb.append("Rendement moyen manquant")
        elif not (RDT_MIN <= r["Rendement moyen (kg/ha)"] <= RDT_MAX):
            pb.append("Rendement moyen hors plage")
        if a_estimation_max and not (r["Estimation  Maximum (Kg)"] > 0):
            pb.append("Estimation max nulle")
        sec = r["Section"]
        if pd.isna(sec) or not str(sec).strip():
            pb.append("Section vide")
        elif str(sec) != str(sec).strip() or str(sec).upper() != r["Section harmonisée"]:
            pb.append("Section mal saisie")
        return ", ".join(pb)

    df["Contrôle"] = df.apply(controle, axis=1)
    df.loc[df["Code planteur"].duplicated(keep=False), "Contrôle"] += " Code en double"
    df["Contrôle"] = df["Contrôle"].str.strip(" ,")
    return df
