"""Les producteurs qui ont livré sont-ils dans le registre ?"""

from __future__ import annotations

import difflib

import pandas as pd

from traca.domaine.codes import _code_planteur_de_plantation, clean_code

AU_REGISTRE = "Oui"
HORS_REGISTRE = "Non"
SANS_REGISTRE = "Registre non chargé"


def verifier_registre(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par producteur ayant livré : est-il dans le registre ?

    Pour un producteur absent, propose un code du registre qui pourrait correspondre :
      - le planteur de la plantation livrée (Farm_ID) s'il est au registre ;
      - sinon un code très proche (faute de frappe, zéro manquant…)."""
    cols = ["Farmer_ID", "Au registre", "Nom au registre", "Code registre suggéré", "Raison de la suggestion",
            "Plantations livrées", "Lignes", "Poids livré (kg)", "Lots", "Première livraison", "Dernière livraison"]
    if liv.empty:
        return pd.DataFrame(columns=cols)
    codes_reg = set(reg["code"]) if len(reg) else set()
    noms = reg.drop_duplicates("code").set_index("code")["nom"] if len(reg) else pd.Series(dtype="string")
    agg = (liv.groupby("farmer_id")
           .agg(brut=("farmer_id_brut", "first"),
                plantations=("farm_id_brut", lambda s: ", ".join(sorted(set(s) - {""}))),
                farms=("farm_id", lambda s: sorted(set(s) - {""})),
                lignes=("poids", "size"), poids=("poids", "sum"), lots=("lot", "nunique"),
                debut=("date", "min"), fin=("date", "max"),
                rapproche=("code_rapproche", lambda s: ", ".join(sorted(set(s) - {""}))),
                deduit=("code_deduit", "sum")))
    liste_reg = sorted(codes_reg)
    rows = []
    for code, a in agg.iterrows():
        sugg, raison = "", ""
        if not codes_reg:
            statut = SANS_REGISTRE
        elif code in codes_reg:
            statut = AU_REGISTRE
            if a["rapproche"]:
                raison = f"code livré écrit « {a['rapproche']} » : rapproché du registre"
            if a["deduit"]:
                raison = (raison + " ; " if raison else "") + \
                    f"{int(a['deduit'])} ligne(s) sans code planteur : déduit de la plantation"
        else:
            statut = HORS_REGISTRE
            via_farm = [c for c in (_code_planteur_de_plantation(f) for f in a["farms"]) if c in codes_reg]
            if via_farm:
                sugg, raison = via_farm[0], f"la plantation livrée appartient à {via_farm[0]}"
            else:
                proche = difflib.get_close_matches(code, liste_reg, n=1, cutoff=0.9)
                if proche:
                    sugg, raison = proche[0], "code très proche dans le registre"
            if a["deduit"]:
                raison = (raison + " ; " if raison else "") + \
                    f"{int(a['deduit'])} ligne(s) sans code planteur : déduit de la plantation"
        rows.append({
            "Farmer_ID": a["brut"] or code,
            "Au registre": statut,
            "Nom au registre": noms.get(code, "") if statut == AU_REGISTRE else (noms.get(sugg, "") if sugg else ""),
            "Code registre suggéré": sugg,
            "Raison de la suggestion": raison,
            "Plantations livrées": a["plantations"],
            "Lignes": int(a["lignes"]),
            "Poids livré (kg)": float(a["poids"]),
            "Lots": int(a["lots"]),
            "Première livraison": a["debut"],
            "Dernière livraison": a["fin"],
        })
    out = pd.DataFrame(rows, columns=cols)
    ordre = {HORS_REGISTRE: 0, AU_REGISTRE: 1, SANS_REGISTRE: 2}
    return (out.assign(_o=out["Au registre"].map(ordre))
            .sort_values(["_o", "Poids livré (kg)"], ascending=[True, False], kind="stable")
            .drop(columns="_o").reset_index(drop=True))


def hors_registre_par_lot(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Par lot d'export : poids et producteurs livrés hors registre (vide si aucun registre)."""
    cols = ["Lot", "Début", "Producteurs", "Producteurs hors registre", "Poids livré (kg)",
            "Poids hors registre (kg)", "Part hors registre"]
    if liv.empty or reg.empty:
        return pd.DataFrame(columns=cols)
    hors = ~liv["farmer_id"].isin(set(reg["code"]))
    d = liv.assign(_hors=hors, _poids_hors=liv["poids"].where(hors, 0),
                   _code_hors=liv["farmer_id"].where(hors))
    out = (d.groupby(d["lot"].fillna(""), sort=False)
           .agg(**{"Début": ("date", "min"), "Producteurs": ("farmer_id", "nunique"),
                   "Producteurs hors registre": ("_code_hors", "nunique"),
                   "Poids livré (kg)": ("poids", "sum"), "Poids hors registre (kg)": ("_poids_hors", "sum")})
           .reset_index(names="Lot"))
    out["Part hors registre"] = (out["Poids hors registre (kg)"]
                                 / out["Poids livré (kg)"].where(out["Poids livré (kg)"] > 0))
    return out.sort_values("Début", kind="stable").reset_index(drop=True)[cols]


def lignes_du_producteur(liv: pd.DataFrame, farmer_id: str) -> pd.DataFrame:
    """Lignes de livraison d'un producteur, tel qu'il apparaît dans verifier_registre (« Farmer_ID »)."""
    # « Farmer_ID » est le code tel qu'écrit dans la livraison : on retrouve le code retenu (registre,
    # rapproché ou déduit de la plantation) pour prendre toutes les lignes du producteur.
    codes = {clean_code(farmer_id)} | set(liv.loc[liv["farmer_id_brut"] == farmer_id, "farmer_id"])
    return _lignes(liv[liv["farmer_id"].isin(codes)])


def lignes_hors_registre(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Toutes les lignes de livraison des producteurs absents du registre (vide sans registre)."""
    if reg.empty:
        return _lignes(liv.iloc[0:0], avec_code=True)
    d = liv[~liv["farmer_id"].isin(set(reg["code"]))]
    return _lignes(d, avec_code=True)


def _lignes(d: pd.DataFrame, avec_code: bool = False) -> pd.DataFrame:
    out = pd.DataFrame({
        "Date": d["date"], "Lot": d["lot"], "Farmer_ID écrit": d["farmer_id_brut"],
        "Code plantation": d["farm_id_brut"], "Poids (kg)": d["poids"], "Sacs": d["sacs"],
        "Coopérative": d["coop"], "Exportateur": d["exportateur"], "Fichier": d["fichier"],
    })
    if avec_code:
        out.insert(0, "Farmer_ID", d["farmer_id"])
        return out.sort_values(["Farmer_ID", "Date"], kind="stable").reset_index(drop=True)
    return out.sort_values("Date", kind="stable").reset_index(drop=True)


def planteurs_sans_livraison(reg: pd.DataFrame, liv: pd.DataFrame) -> pd.DataFrame:
    """Planteurs du registre qui n'ont aucune livraison (après rapprochement des codes),
    les plus grosses estimations en tête."""
    cols = ["Code planteur", "Nom", "Section", "Genre", "Surface (ha)", "Plantations", "Estimation (kg)"]
    if reg.empty:
        return pd.DataFrame(columns=cols)
    livres = set(liv.loc[liv["poids"] > 0, "farmer_id"]) if len(liv) else set()  # livraison à 0 kg : non livré
    d = reg[~reg["code"].isin(livres)].drop_duplicates("code")
    out = pd.DataFrame({
        "Code planteur": d["code_brut"].where(d["code_brut"] != "", d["code"]),
        "Nom": d["nom"], "Section": d["section_brute"], "Genre": d["genre"],
        "Surface (ha)": d["aire"], "Plantations": d["nb_plantations"], "Estimation (kg)": d["estimation"],
    }, columns=cols)
    return out.sort_values(["Estimation (kg)", "Code planteur"], ascending=[False, True],
                           na_position="last", kind="stable").reset_index(drop=True)
