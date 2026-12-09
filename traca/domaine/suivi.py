"""Suivi des livraisons : taux par planteur, statuts, anomalies, lots, sections, indicateurs."""

from __future__ import annotations

import difflib
from collections import defaultdict

import pandas as pd

from traca.domaine.codes import normalize_label
from traca.domaine.registre import RDT_MAX, RDT_MIN

BASE_MAX = "max"            # Estimation Maximum = surface × rendement plafond (600 kg/ha)
BASE_REGISTRE = "registre"  # Estimation (Kg) du registre = surface × rendement moyen
STATUT_HORS = "Hors registre"
STATUT_INCOH = "Code plantation incohérent"
STATUT_AUCUNE = "Aucune livraison"
STATUT_AU_DELA = "Au-delà de l'estimation"
STATUT_DEPASSEMENT = "Dépassement"
STATUT_OK = "Normal"
STATUTS = [STATUT_OK, STATUT_DEPASSEMENT, STATUT_AU_DELA, STATUT_AUCUNE, STATUT_INCOH, STATUT_HORS]


def _variant_anomalies(series: pd.Series, label: str) -> list[dict]:
    """Saisies différentes d'une même valeur + orthographes proches."""
    out = []
    raw = series.dropna().astype(str).str.strip()
    raw = raw[raw != ""]
    groups = defaultdict(set)
    for v in raw.unique():
        groups[normalize_label(v)].add(v)
    for norm, variants in sorted(groups.items()):
        if len(variants) > 1:
            out.append({"Type": f"{label} : écritures différentes (fusionnées)", "Code": "",
                        "Détail": " | ".join(sorted(variants)), "Remarque": f"→ {norm}",
                        "Poids (kg)": None})
    keys = sorted(groups)
    seen = set()
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if (a, b) in seen:
                continue
            if difflib.SequenceMatcher(None, a, b).ratio() >= 0.85:
                seen.add((a, b))
                out.append({"Type": f"{label} : orthographes proches (à vérifier)", "Code": "",
                            "Détail": f"{a}  ≈  {b}", "Remarque": "même valeur ?",
                            "Poids (kg)": None})
    return out


def compute(reg: pd.DataFrame, liv: pd.DataFrame, base: str = BASE_MAX,
            seuil: float = 0.70, dedupe: bool = False) -> dict[str, pd.DataFrame]:
    anomalies: list[dict] = []

    # --- codes planteur manquants ou écrits autrement
    for s in liv.attrs.get("sans_code", []):
        anomalies.append({"Type": "Livraison sans code planteur (non comptée)", "Code": "",
                          "Détail": f"{s['Fichier']} – lot {s['Lot']}",
                          "Remarque": "ni Farmer_ID ni Farm_ID : à compléter", "Poids (kg)": s["Poids (kg)"]})
    if "code_deduit" in liv:
        for _, r in liv[liv["code_deduit"]].iterrows():
            anomalies.append({"Type": "Code planteur absent (déduit du Farm_ID)", "Code": r["farmer_id"],
                              "Détail": f"lot {r['lot']} – plantation {r['farm_id_brut']}",
                              "Remarque": "Farmer_ID vide dans la livraison", "Poids (kg)": float(r["poids"])})
    if "code_rapproche" in liv:
        corr = liv[liv["code_rapproche"] != ""]
        for (code, brut), g in corr.groupby(["farmer_id", "farmer_id_brut"]):
            anomalies.append({"Type": "Code planteur écrit autrement (rapproché du registre)", "Code": code,
                              "Détail": f"écrit « {brut} » dans la livraison",
                              "Remarque": f"{len(g)} ligne(s)", "Poids (kg)": float(g["poids"].sum())})

    # --- doublons exacts de livraison
    key_cols = ["lot", "date", "farmer_id", "farm_id", "poids"]
    dup_mask = liv.duplicated(subset=key_cols, keep="first")
    for _, g in liv[liv.duplicated(subset=key_cols, keep=False)].groupby(key_cols, dropna=False):
        r = g.iloc[0]
        anomalies.append({"Type": "Livraison en double exact", "Code": r["farmer_id"],
                          "Détail": f"lot {r['lot']} – {r['farm_id']} – {r['poids']:.0f} kg",
                          "Remarque": f"{len(g)} lignes" + (" (doublons ignorés)" if dedupe else ""),
                          "Poids (kg)": float(r["poids"]) * (len(g) - 1)})
    if dedupe:
        liv = liv[~dup_mask]

    # --- code plantation incohérent
    incoh = liv[(liv["farm_id"] != "") & ~liv.apply(
        lambda r: r["farm_id"].startswith(r["farmer_id"] + "-"), axis=1)]
    for _, r in incoh.iterrows():
        anomalies.append({"Type": STATUT_INCOH, "Code": r["farmer_id"],
                          "Détail": f"lot {r['lot']} – plantation {r['farm_id']}",
                          "Remarque": "plantation d'un autre planteur ?", "Poids (kg)": float(r["poids"])})

    # --- registre
    dup_reg = reg[reg["code"].duplicated(keep=False)]
    for code in dup_reg["code"].unique():
        anomalies.append({"Type": "Code en double dans le registre", "Code": code, "Détail": "",
                          "Remarque": "", "Poids (kg)": None})
    reg_u = reg.drop_duplicates("code").set_index("code")
    est_col = "estimation_max" if base == BASE_MAX else "estimation"
    if est_col == "estimation_max" and not reg_u["estimation_max"].notna().any():
        est_col = "estimation"  # registre sans « Estimation Maximum » : on prend l'estimation du registre
    for code, r in reg_u.iterrows():
        if not (r[est_col] and r[est_col] > 0):
            anomalies.append({"Type": "Estimation nulle ou manquante", "Code": code,
                              "Détail": str(r["nom"]), "Remarque": f"surface {r['aire']} ha",
                              "Poids (kg)": None})
        rm = r["rdt_moyen"]
        if pd.notna(rm) and not (RDT_MIN <= rm <= RDT_MAX):
            anomalies.append({"Type": f"Rendement moyen hors plage [{RDT_MIN}-{RDT_MAX}] kg/ha",
                              "Code": code, "Détail": str(r["nom"]),
                              "Remarque": f"{rm:,.0f} kg/ha".replace(",", " "), "Poids (kg)": None})

    # --- agrégat par planteur
    agg = liv.groupby("farmer_id").agg(
        livre=("poids", "sum"), nb_lots=("lot", "nunique"), nb_lignes=("poids", "size"),
        premiere=("date", "min"), derniere=("date", "max"),
        plantations=("farm_id", lambda s: ", ".join(sorted(set(s) - {""}))))
    incoh_ids = set(incoh["farmer_id"])

    codes = list(reg_u.index) + [c for c in agg.index if c not in reg_u.index]
    rows = []
    for code in codes:
        in_reg = code in reg_u.index
        r = reg_u.loc[code] if in_reg else None
        a = agg.loc[code] if code in agg.index else None
        est = float(r[est_col]) if in_reg and pd.notna(r[est_col]) else 0.0
        livre = float(a["livre"]) if a is not None else 0.0
        taux = livre / est if est > 0 else None
        if not in_reg:
            statut = STATUT_HORS
        elif code in incoh_ids:
            statut = STATUT_INCOH
        elif livre == 0:
            statut = STATUT_AUCUNE
        elif taux is not None and taux > 1:
            statut = STATUT_AU_DELA
        elif taux is not None and taux >= seuil:
            statut = STATUT_DEPASSEMENT
        else:
            statut = STATUT_OK
        rows.append({
            "Code planteur": code,
            "Nom": r["nom"] if in_reg else None,
            "Genre": r["genre"] if in_reg else None,
            "Section": r["section"] if in_reg else None,
            "Surface (ha)": float(r["aire"]) if in_reg and pd.notna(r["aire"]) else None,
            "Estimation (kg)": est if in_reg else None,
            "Livré (kg)": livre,
            "Reste à livrer (kg)": (est - livre) if in_reg else None,
            "Taux de livraison": taux,
            "Nb livraisons": int(a["nb_lignes"]) if a is not None else 0,  # lignes de livraison
            "Nb lots": int(a["nb_lots"]) if a is not None else 0,
            "Première livraison": a["premiere"] if a is not None else pd.NaT,
            "Dernière livraison": a["derniere"] if a is not None else pd.NaT,
            "Plantations livrées": a["plantations"] if a is not None else "",
            "Statut": statut,
        })
    planteurs = pd.DataFrame(rows)

    for _, p in planteurs[planteurs["Statut"] == STATUT_HORS].iterrows():
        anomalies.append({"Type": STATUT_HORS, "Code": p["Code planteur"],
                          "Détail": p["Plantations livrées"], "Remarque": f"{p['Nb lots']} lot(s)",
                          "Poids (kg)": p["Livré (kg)"]})

    # --- variantes d'écriture
    anomalies += _variant_anomalies(reg["section_brute"], "Section")
    anomalies += _variant_anomalies(liv["coop_brute"], "Coopérative")
    anomalies += _variant_anomalies(liv["exportateur_brut"], "Exportateur")

    # --- lots
    hors_ids = set(planteurs.loc[planteurs["Statut"] == STATUT_HORS, "Code planteur"])
    lots = (liv.assign(hors=liv["farmer_id"].isin(hors_ids))
            .groupby("lot", dropna=False)
            .agg(Fichier=("fichier", lambda s: ", ".join(sorted(set(s.dropna().astype(str))))),
                 Début=("date", "min"), Fin=("date", "max"),
                 Exportateur=("exportateur_brut", lambda s: ", ".join(sorted(set(s.dropna())))),
                 Lignes=("poids", "size"), Producteurs=("farmer_id", "nunique"),
                 Poids_kg=("poids", "sum"),
                 Hors_registre_kg=("poids", lambda s: 0.0))
            .reset_index().rename(columns={"lot": "Lot"}))
    hors_by_lot = liv[liv["farmer_id"].isin(hors_ids)].groupby("lot")["poids"].sum()
    lots["Hors_registre_kg"] = lots["Lot"].map(hors_by_lot).fillna(0)
    lots = lots.sort_values("Début").reset_index(drop=True)

    # --- évolution journalière
    daily = (liv.dropna(subset=["date"]).groupby(liv["date"].dt.normalize())["poids"].sum()
             .sort_index().rename("Poids livré (kg)").to_frame())
    daily["Cumul (t)"] = daily["Poids livré (kg)"].cumsum() / 1000
    daily = daily.reset_index().rename(columns={"date": "Date"})

    # --- sections
    reg_p = planteurs[planteurs["Statut"] != STATUT_HORS]
    sections = (reg_p.groupby("Section", dropna=False)
                .agg(Planteurs=("Code planteur", "count"),
                     Livreurs=("Livré (kg)", lambda s: int((s > 0).sum())),
                     Surface_ha=("Surface (ha)", "sum"), Estimation_kg=("Estimation (kg)", "sum"),
                     Livré_kg=("Livré (kg)", "sum"))
                .reset_index())
    sections["Taux"] = sections["Livré_kg"] / sections["Estimation_kg"].where(sections["Estimation_kg"] > 0)
    sections = sections.sort_values("Livré_kg", ascending=False).reset_index(drop=True)

    anomalies_df = pd.DataFrame(anomalies, columns=["Type", "Code", "Détail", "Remarque", "Poids (kg)"])

    est_total = float(reg_p["Estimation (kg)"].sum())
    livre_total = float(liv["poids"].sum())
    kpis = {
        "planteurs_registre": int(len(reg_u)),
        "livreurs": int(liv["farmer_id"].nunique()),
        "livreurs_registre": int(((planteurs["Livré (kg)"] > 0) & (planteurs["Statut"] != STATUT_HORS)).sum()),
        "sans_livraison": int((planteurs["Statut"] == STATUT_AUCUNE).sum()),
        "hors_registre": len(hors_ids),
        "poids_hors_registre": float(liv.loc[liv["farmer_id"].isin(hors_ids), "poids"].sum()),
        "estimation_t": est_total / 1000,
        "livre_t": livre_total / 1000,
        "taux_global": livre_total / est_total if est_total else None,
        "depassement": int(planteurs["Statut"].isin([STATUT_DEPASSEMENT, STATUT_AU_DELA]).sum()),
        "au_dela": int((planteurs["Statut"] == STATUT_AU_DELA).sum()),
        "lots": int(liv["lot"].nunique()),
        "lignes": int(len(liv)),
        "doublons": int(dup_mask.sum()),
        "sans_code_lignes": len(liv.attrs.get("sans_code", [])),
        "codes_rapproches": int(liv.loc[liv.get("code_rapproche", pd.Series("", index=liv.index)) != "",
                                        "farmer_id"].nunique()),
        "date_min": liv["date"].min(),
        "date_max": liv["date"].max(),
    }
    return {"planteurs": planteurs, "lots": lots, "daily": daily, "sections": sections,
            "anomalies": anomalies_df, "kpis": pd.Series(kpis)}
