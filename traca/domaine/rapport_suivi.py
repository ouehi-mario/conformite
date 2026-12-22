"""Rapport de suivi de traçabilité : producteurs à surveiller, avec leurs livraisons lot par lot.

Trois listes, tirées du suivi (feuille SUIVI TRACA) et des livraisons :
  - alerte       : producteurs du registre dont le % LIV est entre SEUIL (70 %) et 100 % compris ;
  - dépassement  : producteurs du registre qui ont livré plus que leur estimation (% LIV > 100 %) ;
  - hors registre: producteurs livrés absents du registre chargé.
Une ligne par producteur et par lot livré : n° de lot, date de livraison du lot (première livraison du
producteur dans ce lot), volume du lot, volume total livré, estimation du registre, % LIV.
Synthèse par lot : pour chaque lot concerné et chaque type d'observation, producteurs, volume et sacs concernés,
à côté du volume et des sacs de tout le lot.

Calculs purs ; la mise en page PDF est dans traca.infrastructure.pdf.rapport_suivi."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from traca.domaine.suivi_traca import SEUIL, lot_col

NB_LIVRAISONS = "Nb livraisons"   # lots livrés par le producteur (= NBRE DE LIVRAISON du SUIVI TRACA)
COLS_REGISTRE = ["Code planteur", "Nom", "Section", "N° lot", "Date de livraison", "Volume livré (kg)",
                 "Livré total (kg)", NB_LIVRAISONS, "Estimation (kg)", "% LIV", "Nb sacs"]
RESTE = "Reste à livrer (kg)"
EXCEDENT = "Excédent (kg)"
COLS_HORS = ["Code planteur livré", "Code(s) plantation", "N° lot", "Date de livraison", "Volume livré (kg)",
             "Livré total (kg)", NB_LIVRAISONS, "Code registre suggéré", "Nb sacs"]
OBS_DEPASSEMENT = "Dépassement (plus de 100 %)"
OBS_ALERTE = f"Alerte ({round(SEUIL * 100)} % à 100 %)"
OBS_HORS = "Hors registre"
COLS_LOTS = ["N° lot", "Date du lot", "Observation", "Producteurs", "Volume concerné (kg)", "Nb sacs concernés",
             "Volume total du lot (kg)", "Nb sacs du lot"]


@dataclass
class Rapport:
    titre: str
    registre_charge: bool
    alerte: pd.DataFrame          # SEUIL <= % LIV <= 100 %
    depassement: pd.DataFrame     # % LIV > 100 %
    hors_registre: pd.DataFrame   # producteurs livrés absents du registre
    synthese: dict = field(default_factory=dict)
    lots: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=COLS_LOTS))  # synthèse par lot


def _texte(v) -> str:
    return "" if v is None or (not isinstance(v, str) and pd.isna(v)) else str(v).strip()


def _lot(v) -> str:
    s = _texte(v)
    return s[:-2] if s.endswith(".0") else s


def _livraisons_par_lot(table: pd.DataFrame, lots: list[str], masque: pd.Series, extra: str) -> pd.DataFrame:
    """Une ligne par producteur sélectionné et par lot livré (POIDS > 0), lots dans l'ordre des dates.
    Producteurs du plus fort % LIV au plus faible."""
    sel = table[masque].sort_values(["% LIV", "_cle"], ascending=[False, True], kind="stable")
    rows = []
    for _, r in sel.iterrows():
        est, total = float(r["Estimation (Kg)"]), float(r["LIV TOTAL 2025-2026 (Kg)"])
        livraisons = []
        for i, lot in enumerate(lots, start=1):
            poids = r.get(lot_col(i, lot, "POIDS"), 0) or 0
            if poids > 0:
                livraisons.append((r.get(lot_col(i, lot, "DATE"), pd.NaT), lot, float(poids),
                                   r.get(lot_col(i, lot, "NBRE SACS"))))
        livraisons.sort(key=lambda x: (pd.isna(x[0]), x[0] if pd.notna(x[0]) else pd.Timestamp.min))
        for date, lot, poids, sacs in livraisons:
            rows.append({
                "Code planteur": r["CODE PLANTEUR"], "Nom": _texte(r["NOMS"]), "Section": _texte(r["SECTION"]),
                "N° lot": lot, "Date de livraison": date, "Volume livré (kg)": poids,
                "Livré total (kg)": total, NB_LIVRAISONS: len(livraisons), "Estimation (kg)": est,
                "% LIV": float(r["% LIV"]),
                extra: (est - total) if extra == RESTE else (total - est),
                "Nb sacs": float(sacs) if sacs is not None and pd.notna(sacs) else float("nan"),
            })
    return pd.DataFrame(rows, columns=COLS_REGISTRE + [extra])


def _hors_registre(liv: pd.DataFrame, codes_registre: set, suggestions: dict) -> pd.DataFrame:
    """Une ligne par producteur absent du registre et par lot, les plus gros volumes en tête."""
    d = liv[~liv["farmer_id"].isin(codes_registre)].copy()
    if d.empty:
        return pd.DataFrame(columns=COLS_HORS)
    d["_lot"] = d["lot"].map(_lot)
    brut = d["farmer_id_brut"] if "farmer_id_brut" in d else d["farmer_id"]
    d["_brut"] = brut.map(_texte)
    d["_farm"] = (d["farm_id_brut"] if "farm_id_brut" in d else d["farm_id"]).map(_texte)
    total = d.groupby("farmer_id")["poids"].sum()
    ecrit = d.groupby("farmer_id")["_brut"].first()  # une seule écriture par producteur, pour tous ses lots
    if "sacs" not in d:
        d["sacs"] = float("nan")
    d["sacs"] = pd.to_numeric(d["sacs"], errors="coerce")
    g = d.groupby(["farmer_id", "_lot"], sort=False).agg(date=("date", "min"), poids=("poids", "sum"),
                                                          sacs=("sacs", lambda x: x.sum(min_count=1)))
    nb_lots = g.groupby(level=0).size()   # lots livrés par producteur
    plantations = d.groupby("farmer_id")["_farm"].agg(lambda s: ", ".join(sorted(set(s) - {""})))
    rows = [{
        "Code planteur livré": ecrit.get(code) or code, "Code(s) plantation": plantations.get(code, ""),
        "N° lot": lot, "Date de livraison": a["date"], "Volume livré (kg)": float(a["poids"]),
        "Livré total (kg)": float(total[code]), NB_LIVRAISONS: int(nb_lots[code]),
        "Code registre suggéré": suggestions.get(code, ""),
        "Nb sacs": float(a["sacs"]), "_cle": code,
    } for (code, lot), a in g.iterrows()]
    out = pd.DataFrame(rows)
    out["_date"] = out["Date de livraison"].fillna(pd.Timestamp.max)
    out = out.sort_values(["Livré total (kg)", "_cle", "_date"], ascending=[False, True, True], kind="stable")
    return out[COLS_HORS].reset_index(drop=True)


def _synthese_lots(depassement: pd.DataFrame, alerte: pd.DataFrame, hors: pd.DataFrame,
                   liv: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par lot concerné et par type d'observation : producteurs, volume et sacs concernés, avec le
    volume et les sacs de tout le lot (toutes livraisons). Lots dans l'ordre de leur date, puis dépassement,
    alerte, hors registre."""
    morceaux = []
    for obs, df, code in ((OBS_DEPASSEMENT, depassement, "Code planteur"), (OBS_ALERTE, alerte, "Code planteur"),
                          (OBS_HORS, hors, "Code planteur livré")):
        if len(df):
            g = (df.groupby("N° lot", sort=False)
                 .agg(producteurs=(code, "nunique"), volume=("Volume livré (kg)", "sum"),
                      sacs=("Nb sacs", lambda x: x.sum(min_count=1)))
                 .reset_index())
            g["Observation"], g["_ordre"] = obs, len(morceaux)
            morceaux.append(g)
    if not morceaux:
        return pd.DataFrame(columns=COLS_LOTS)
    out = pd.concat(morceaux, ignore_index=True)
    d = liv.assign(_lot=liv["lot"].map(_lot), _sacs=pd.to_numeric(liv["sacs"], errors="coerce")
                   if "sacs" in liv else float("nan"))
    par_lot = d.groupby("_lot").agg(date=("date", "min"), poids=("poids", "sum"),
                                    sacs=("_sacs", lambda x: x.sum(min_count=1)))
    out["Date du lot"] = out["N° lot"].map(par_lot["date"])
    out["Volume total du lot (kg)"] = out["N° lot"].map(par_lot["poids"])
    out["Nb sacs du lot"] = out["N° lot"].map(par_lot["sacs"])
    out = out.rename(columns={"producteurs": "Producteurs", "volume": "Volume concerné (kg)",
                              "sacs": "Nb sacs concernés"})
    out["_date"] = out["Date du lot"].fillna(pd.Timestamp.max)
    out = out.sort_values(["_date", "N° lot", "_ordre"], kind="stable")
    return out[COLS_LOTS].reset_index(drop=True)


def construire(table: pd.DataFrame, lots: list[str], reg: pd.DataFrame, liv: pd.DataFrame, titre: str = "",
               suggestions: dict | None = None) -> Rapport:
    """table : feuille SUIVI TRACA (stt.build, saisies appliquées) ; lots : ordre des chargements ;
    suggestions : {code livré normalisé: code du registre suggéré} pour les producteurs hors registre."""
    codes_registre = set(reg["code"]) if len(reg) else set()
    au_registre = table["_cle"].isin(codes_registre) if len(table) else pd.Series(dtype=bool)
    est = table["Estimation (Kg)"] if len(table) else pd.Series(dtype=float)
    taux = table["% LIV"] if len(table) else pd.Series(dtype=float)
    livre = table["LIV TOTAL 2025-2026 (Kg)"] if len(table) else pd.Series(dtype=float)
    m_alerte = au_registre & (est > 0) & (taux >= SEUIL) & (taux <= 1)
    m_dep = au_registre & (est > 0) & (taux > 1)
    m_sans_est = au_registre & ~(est > 0) & (livre > 0)
    alerte = _livraisons_par_lot(table, lots, m_alerte, RESTE)
    depassement = _livraisons_par_lot(table, lots, m_dep, EXCEDENT)
    hors = _hors_registre(liv, codes_registre, suggestions or {}) if codes_registre else \
        pd.DataFrame(columns=COLS_HORS)

    du_registre = table[au_registre] if len(table) else table
    est_tot = float(du_registre["Estimation (Kg)"].sum()) if len(du_registre) else 0.0
    livre_reg = float(du_registre["LIV TOTAL 2025-2026 (Kg)"].sum()) if len(du_registre) else 0.0
    dates = liv["date"].dropna() if len(liv) else pd.Series(dtype="datetime64[ns]")
    hors_liv = liv[~liv["farmer_id"].isin(codes_registre)] if codes_registre else liv.iloc[0:0]
    synthese = {
        "producteurs_livreurs": int(liv["farmer_id"].nunique()) if len(liv) else 0,
        "volume_livre": float(liv["poids"].sum()) if len(liv) else 0.0,
        "lots": len([l for l in lots if l]),
        "periode": (dates.min(), dates.max()) if len(dates) else (pd.NaT, pd.NaT),
        "planteurs_registre": len(codes_registre),
        "estimation_registre": est_tot,
        "livre_registre": livre_reg,
        "taux_global": livre_reg / est_tot if est_tot else 0.0,
        "alerte_producteurs": int(m_alerte.sum()),
        "alerte_volume": float(livre[m_alerte].sum()) if len(table) else 0.0,
        "depassement_producteurs": int(m_dep.sum()),
        "depassement_volume": float(livre[m_dep].sum()) if len(table) else 0.0,
        "depassement_excedent": float((livre - est)[m_dep].sum()) if len(table) else 0.0,
        "hors_producteurs": int(hors_liv["farmer_id"].nunique()),
        "hors_volume": float(hors_liv["poids"].sum()),
        "sans_estimation": int(m_sans_est.sum()),
    }
    return Rapport(titre, bool(codes_registre), alerte, depassement, hors, synthese,
                   _synthese_lots(depassement, alerte, hors, liv))
