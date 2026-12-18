"""Feuille « SUIVI TRACA 25-26 » : une ligne par planteur, un bloc par chargement (lot d'export).

Chaque colonne reprend la formule Excel d'origine :
  A  CODE PLANTEUR              = code du REGISTRE chargé (ordre du registre) ; « - » pour un
                                  producteur livré mais absent du registre
  B  CODE PLANTATION (Livraison)= Farm_ID des LIVRAISONS chargées (1re ligne du planteur), sinon « - »
  C  CODE PLANTEUR LIVRAISON    = Farmer_ID des LIVRAISONS chargées (1re ligne du planteur), sinon « - »
  D  NOMS / E GENRE / F NBRE PLANTATIONS / G Sup. cacao (Ha) / J SECTION  ← registre
  H  Estimation                 = surface × rendement moyen
  I  Rendement (Kg/Ha)          = H / G
  K  DERNIÈRE LIVRAISON         = MAXIFS(date) si M > 0
  L  NBRE DE LIVRAISON          = nombre de chargements avec POIDS > 0
  M  LIV TOTAL                  = somme des POIDS des chargements
  N  RESTE A LIVRER             = H - M
  O  % LIV                      = M / H
  P  OBSERVATION                = Hors registre / Code plantation incohérent / Aucune livraison /
                                  Livré sans estimation / Dépassement (% LIV > 100 %) / Alerte ≥ 70 % (SEUIL)
  Q  NBRE SACS TOTAL            = somme des NBRE SACS des chargements
  Chargement n (lot d'export) : DATE (MINIFS), POIDS (SUMIFS), NBRE SACS, N° BA (saisie)

Calculs purs ; la lecture et l'export Excel sont dans traca.infrastructure.excel.suivi_traca."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from traca.domaine.codes import plantation_incoherente

SHEET_NAME = "SUIVI TRACA  25-26"
TITRE = "SUIVI LIVRAISON (RA) SOCAMEA  25-26"
EXPLICATION = ("Calculé automatiquement depuis les feuilles Registre (Par_planteur) et Livraison (OCEAN). "
               "Chargement = lot d'export. CODE PLANTATION et CODE PLANTEUR LIVRAISON (fond vert) viennent "
               "des Livraisons. NBRE SACS est repris des livraisons quand elles l'indiquent ; "
               "NBRE SACS et N° BA (fond crème) restent modifiables.")
SEUIL = 0.7  # alerte : part de l'estimation déjà livrée
BASE_COLS = [
    ("CODE PLANTEUR", None), ("CODE PLANTATION (Livraison)", None), ("CODE PLANTEUR LIVRAISON", None),
    ("NOMS", None), ("GENRE", None), ("NBRE PLANTATIONS", None), ("Sup. cacao (Ha)", None),
    ("Estimation max 2025-2026 (Kg)", "Estimation"), ("Estimation max 2025-2026 (Kg)", "Rendement (Kg/Ha)"),
    ("SECTION", None), ("DERNIÈRE LIVRAISON", None), ("NBRE DE LIVRAISON", None),
    ("LIV TOTAL 2025-2026 (Kg)", None), ("RESTE A LIVRER (Kg)", None), ("% LIV", None),
    ("OBSERVATION", None), ("NBRE SACS TOTAL", None),  # Q
]
# Noms « à plat » utilisés dans l'application (uniques)
FLAT_BASE = ["CODE PLANTEUR", "CODE PLANTATION (Livraison)", "CODE PLANTEUR LIVRAISON", "NOMS", "GENRE",
             "NBRE PLANTATIONS", "Sup. cacao (Ha)", "Estimation (Kg)", "Rendement (Kg/Ha)", "SECTION",
             "DERNIÈRE LIVRAISON", "NBRE DE LIVRAISON", "LIV TOTAL 2025-2026 (Kg)", "RESTE A LIVRER (Kg)",
             "% LIV", "OBSERVATION", "NBRE SACS TOTAL"]
SOUS_COLS = ["DATE", "POIDS", "NBRE SACS", "N° BA"]
OBS_HORS = "Hors registre"
OBS_INCOH = "Code plantation incohérent"
OBS_AUCUNE = "Aucune livraison"
OBS_DEP = "Dépassement"                          # livré > estimation (% LIV > 100 %)
OBS_ALERTE = f"Alerte ≥ {round(SEUIL * 100)} %"   # % LIV entre SEUIL et 100 % compris
OBS_SANS_EST = "Livré sans estimation"


def lot_col(i: int, lot: str, sous: str) -> str:
    return f"Ch.{i} · {lot} · {sous}"


@dataclass
class Layout:
    """Éléments repris d'une feuille SUIVI TRACA existante."""
    lots: list[str] = field(default_factory=list)          # ordre des chargements (ligne 5)
    saisies: dict[tuple[str, str], dict] = field(default_factory=dict)  # (code, lot) -> {sacs, ba}
    notes: dict[str, str] = field(default_factory=dict)    # code -> note colonne Q
    titre: str = TITRE


def _lot_str(v) -> str:
    s = str(v).strip()
    return s[:-2] if s.endswith(".0") else s
CONTROLE_COL = "CONTRÔLE CODE LIVRAISON"
CTRL_OK = "OK"
CTRL_ABSENT = "ABSENT DU REGISTRE"
CTRL_SANS_REG = "Registre non chargé"
CTRL_ECRIT = "Écrit autrement au registre"
CTRL_PER_FARM = "Corrigé par Per farm"


def controle_code(code: str, livre: bool, in_reg: set, reg_brut: set, variantes, code_registre: str,
                  per_farm=None) -> str:
    """Le CODE PLANTEUR LIVRAISON figure-t-il dans les CODE PLANTEUR du registre ?
    « » si le planteur n'a pas livré (rien à contrôler). per_farm : {code retenu: Farmer_ID livrés remplacés
    par le planteur de leur code plantation dans « Per farm »}."""
    if not livre:
        return ""
    if not in_reg:
        return CTRL_SANS_REG
    if code not in in_reg:
        return CTRL_ABSENT
    livres = (per_farm or {}).get(code)
    if livres:
        return f"{CTRL_PER_FARM} : {', '.join(livres)} → {code_registre}"
    ecrits = variantes.get(code, []) if hasattr(variantes, "get") else []
    autres = [v for v in ecrits if v not in reg_brut]
    if autres:
        return f"{CTRL_ECRIT} : {', '.join(autres)} → {code_registre}"
    return CTRL_OK


def est_signale(valeur: str) -> bool:
    return bool(valeur) and valeur != CTRL_OK


def build(reg: pd.DataFrame, liv: pd.DataFrame, layout: Layout | None = None,
          ajouter_manquants: bool = False) -> dict:
    """Construit la feuille (sans les saisies manuelles, ajoutées ensuite par apply_saisies)."""
    layout = layout or Layout()
    liv = liv.copy()
    liv["lot"] = liv["lot"].map(_lot_str)

    # ordre des chargements : celui de la feuille, puis les nouveaux lots par date
    ordre = [l for l in layout.lots]
    nouveaux = (liv[~liv["lot"].isin(ordre)].groupby("lot")["date"].min().sort_values().index.tolist())
    ordre += nouveaux

    reg_u = reg.drop_duplicates("code")
    reg_codes = list(reg_u["code"])
    in_reg = set(reg_codes)
    reg_idx = reg_u.set_index("code")

    codes = list(reg_codes)
    ajoutes = []
    if ajouter_manquants:
        for code in liv["farmer_id"]:  # ordre d'apparition dans OCEAN, comme la macro
            if code not in in_reg and code not in ajoutes:
                ajoutes.append(code)
        codes += ajoutes

    first = liv.drop_duplicates("farmer_id").set_index("farmer_id")
    # codes planteur tels qu'écrits dans les livraisons (contrôle C ∈ codes du registre)
    brut_col = "farmer_id_brut" if "farmer_id_brut" in liv else "farmer_id"
    variantes = liv.groupby("farmer_id")[brut_col].agg(lambda s: sorted({str(x) for x in s if str(x)}))
    reg_brut = {str(x) for x in reg_u.get("code_brut", reg_u["code"])} if len(reg_u) else set()
    per_farm = {}
    if "code_per_farm" in liv:
        corr = liv[liv["code_per_farm"] != ""]
        per_farm = corr.groupby("farmer_id")[brut_col].agg(lambda s: sorted({str(x) for x in s if str(x)})).to_dict()
    incoh_mask = pd.Series([plantation_incoherente(f, c) for f, c in zip(liv["farm_id"], liv["farmer_id"])],
                           index=liv.index, dtype=bool)
    incoh_codes = set(liv.loc[incoh_mask, "farmer_id"])
    if "sacs" not in liv:
        liv["sacs"] = pd.NA
    liv["sacs"] = pd.to_numeric(liv["sacs"], errors="coerce")
    par_lot = liv.groupby(["farmer_id", "lot"]).agg(poids=("poids", "sum"), date=("date", "min"),
                                                     sacs=("sacs", lambda x: x.sum(min_count=1)))
    sacs_lot = par_lot["sacs"].unstack().reindex(columns=ordre)
    poids_lot = par_lot["poids"].unstack(fill_value=0).reindex(columns=ordre, fill_value=0)
    date_lot = par_lot["date"].unstack().reindex(columns=ordre)
    derniere = liv.groupby("farmer_id")["date"].max()

    rows = []
    for code in codes:
        r = reg_idx.loc[code] if code in in_reg else None
        livre = code in first.index
        row = {
            "_cle": code,  # clé interne (code normalisé) : saisies, filtres
            # A : registre chargé ; B et C : livraisons chargées
            "CODE PLANTEUR": (r["code_brut"] or code) if r is not None else "-",
            "CODE PLANTATION (Livraison)": (first.at[code, "farm_id_brut"] or "-") if livre else "-",
            "CODE PLANTEUR LIVRAISON": (first.at[code, "farmer_id_brut"] or code) if livre else "-",
            "NOMS": r["nom"] if r is not None else "-",
            "GENRE": r["genre"] if r is not None else "-",
            "NBRE PLANTATIONS": (r["nb_plantations"] if r is not None and pd.notna(r["nb_plantations"]) else 0),
            "Sup. cacao (Ha)": (float(r["aire"]) if r is not None and pd.notna(r["aire"]) else 0.0),
        }
        # Estimation du registre (complétée par surface × rendement moyen quand elle est absente)
        est = float(r["estimation"]) if r is not None and pd.notna(r["estimation"]) else 0.0
        row["Estimation (Kg)"] = float(est)
        row["Rendement (Kg/Ha)"] = est / row["Sup. cacao (Ha)"] if row["Sup. cacao (Ha)"] else 0.0
        if r is not None:
            sec = r["section_brute"]
            row["SECTION"] = "" if pd.isna(sec) else str(sec)
        else:
            row["SECTION"] = "-"
        total, nb = 0.0, 0
        lot_vals = {}
        for i, lot in enumerate(ordre, start=1):
            p = float(poids_lot.at[code, lot]) if code in poids_lot.index else 0.0
            d = date_lot.at[code, lot] if (code in date_lot.index and p > 0) else pd.NaT
            lot_vals[lot_col(i, lot, "DATE")] = d
            lot_vals[lot_col(i, lot, "POIDS")] = p
            sc_ = sacs_lot.at[code, lot] if (code in sacs_lot.index and p > 0) else None
            lot_vals[lot_col(i, lot, "NBRE SACS")] = None if sc_ is None or pd.isna(sc_) else float(sc_)
            lot_vals[lot_col(i, lot, "N° BA")] = None
            total += p
            nb += p > 0
        row["DERNIÈRE LIVRAISON"] = derniere.get(code, pd.NaT) if total > 0 else pd.NaT
        row["NBRE DE LIVRAISON"] = int(nb)
        row["LIV TOTAL 2025-2026 (Kg)"] = total
        row["RESTE A LIVRER (Kg)"] = est - total
        taux = total / est if est else 0.0
        row["% LIV"] = taux
        if code not in in_reg:
            obs = OBS_HORS
        elif code in incoh_codes:
            obs = OBS_INCOH
        elif total == 0:
            obs = OBS_AUCUNE
        elif not est:
            obs = OBS_SANS_EST
        elif taux > 1:
            obs = OBS_DEP
        elif taux >= SEUIL:
            obs = OBS_ALERTE
        else:
            obs = ""
        row["OBSERVATION"] = obs
        row[CONTROLE_COL] = controle_code(code, livre, in_reg, reg_brut, variantes,
                                          r["code_brut"] if r is not None else "", per_farm)
        row["NOTE"] = layout.notes.get(code, "Ajouté (producteur manquant)" if code in ajoutes else "")
        row.update(lot_vals)
        rows.append(row)

    # colonnes posées d'avance : sans aucun planteur, la feuille reste valide (vide)
    colonnes = (["_cle", *FLAT_BASE[:-1], CONTROLE_COL, "NOTE"]
                + [lot_col(i, lot, s) for i, lot in enumerate(ordre, start=1) for s in SOUS_COLS])
    table = pd.DataFrame(rows, columns=colonnes)
    for c in table.columns:
        if c.endswith("· DATE") or c == "DERNIÈRE LIVRAISON":
            table[c] = pd.to_datetime(table[c])
        elif c.endswith("· NBRE SACS"):
            table[c] = pd.to_numeric(table[c], errors="coerce").astype("Float64")
        elif c.endswith("· N° BA"):
            table[c] = pd.Series([pd.NA] * len(table), dtype="string")

    # --- indicateurs du haut de la feuille
    hors = liv[~liv["farmer_id"].isin(in_reg)]
    m4 = float(table["LIV TOTAL 2025-2026 (Kg)"].sum())
    ind = {
        "hors_producteurs": int(hors["farmer_id"].nunique()),           # M2
        "hors_poids": float(hors["poids"].sum()),                      # P2
        "ecart": round(float(liv["poids"].sum()) - m4),                # U2
        "lignes_incoherentes": int(incoh_mask.sum()),                  # Y2
        "hors_lignes": int(len(hors)),                                 # M3
        "doublons_registre": int(reg["code"].duplicated().sum()),      # P3
        "lots_hors_feuille": nouveaux if layout.lots else [],
        "ajoutes": ajoutes,
    }
    if ind["hors_producteurs"] == 0 and ind["doublons_registre"] == 0 and ind["ecart"] == 0 \
            and ind["lignes_incoherentes"] == 0:
        ind["statut"] = "OK : livreurs au Registre et codes plantation cohérents"
    elif ind["ecart"] != 0:
        ind["statut"] = "À VÉRIFIER : producteur livré absent du suivi (cliquer sur Ajouter)"
    else:
        ind["statut"] = "À VÉRIFIER : voir OBSERVATION (Hors registre / Code plantation incohérent)"
    table = total_sacs(table)
    return {"table": table, "lots": ordre, "ind": ind}


def apply_saisies(table: pd.DataFrame, lots: list[str], saisies: dict[tuple[str, str], dict]) -> pd.DataFrame:
    """Ajoute NBRE SACS et N° BA saisis à la main (prioritaires sur les valeurs des livraisons)."""
    if not saisies:
        return total_sacs(table)
    t = table.copy()
    pos = {code: i for i, code in enumerate(t["_cle"])}
    for i, lot in enumerate(lots, start=1):
        cs, cb = lot_col(i, lot, "NBRE SACS"), lot_col(i, lot, "N° BA")
        for (code, l), v in saisies.items():
            if l != lot or code not in pos:
                continue
            if v.get("sacs") not in (None, ""):
                t.iat[pos[code], t.columns.get_loc(cs)] = float(v["sacs"])
            if v.get("ba") not in (None, ""):
                t.iat[pos[code], t.columns.get_loc(cb)] = str(v["ba"])
    return total_sacs(t)


def total_sacs(table: pd.DataFrame) -> pd.DataFrame:
    """Colonne Q « NBRE SACS TOTAL » = somme des NBRE SACS de tous les chargements."""
    cols = [c for c in table.columns if c.endswith("· NBRE SACS")]
    t = table.copy()
    t["NBRE SACS TOTAL"] = (t[cols].apply(pd.to_numeric, errors="coerce").fillna(0).sum(axis=1)
                            if cols else 0.0)
    return t
ORDRE_LIVRES = "Livrés d'abord"
ORDRE_VOLUME = "Plus gros volumes"
ORDRE_RECENT = "Livraison la plus récente"
ORDRE_REGISTRE = "Ordre du registre"
ORDRES = [ORDRE_LIVRES, ORDRE_VOLUME, ORDRE_RECENT, ORDRE_REGISTRE]


def trier(table: pd.DataFrame, ordre: str = ORDRE_LIVRES) -> pd.DataFrame:
    """Ordre des lignes du suivi. Tri stable : à égalité, l'ordre du registre est conservé."""
    if ordre == ORDRE_REGISTRE or table.empty:
        return table.reset_index(drop=True)
    livre = table["LIV TOTAL 2025-2026 (Kg)"] > 0
    t = table.assign(_livre=livre)
    if ordre == ORDRE_VOLUME:
        t = t.sort_values(["_livre", "LIV TOTAL 2025-2026 (Kg)"], ascending=[False, False], kind="stable")
    elif ordre == ORDRE_RECENT:
        t = t.sort_values(["_livre", "DERNIÈRE LIVRAISON"], ascending=[False, False], kind="stable",
                          na_position="last")
    else:  # livrés d'abord, puis non livrés ; ordre du registre dans chaque groupe
        t = t.sort_values("_livre", ascending=False, kind="stable")
    return t.drop(columns="_livre").reset_index(drop=True)


def totals(table: pd.DataFrame) -> dict[str, float]:
    """Ligne 4 « TOTAL » de la feuille."""
    out = {}
    for c in ("Sup. cacao (Ha)", "Estimation (Kg)", "NBRE DE LIVRAISON", "LIV TOTAL 2025-2026 (Kg)",
              "RESTE A LIVRER (Kg)", "NBRE SACS TOTAL"):
        out[c] = float(table[c].sum())
    h = out["Estimation (Kg)"]
    out["% LIV"] = out["LIV TOTAL 2025-2026 (Kg)"] / h if h else 0.0
    for c in table.columns:
        if c.endswith("· POIDS") or c.endswith("· NBRE SACS"):
            out[c] = float(pd.to_numeric(table[c], errors="coerce").fillna(0).sum())
    return out
