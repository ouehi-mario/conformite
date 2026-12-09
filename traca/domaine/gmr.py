"""Registre des membres du groupe Rainforest Alliance (GMR, annexe S13) : mise en forme, contrôles,
synthèses. Règles pures : les tableaux arrivent avec les noms internes ci-dessous (voir
traca.infrastructure.excel.gmr pour la lecture du classeur).

Les trois onglets sont reliés par l'identifiant interne d'exploitation (« id ») :
  1. exploitations (une ligne par membre), 2. produits certifiés (une ligne par exploitation et
  produit), 3. unités agricoles (une ligne par parcelle, avec coordonnées GPS)."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

# Noms internes, par numéro de colonne du modèle RA (identiques en français et en anglais)
COLS_EXPLOITATION = {
    1: "id", 2: "id_national_exploitation", 3: "village", 4: "district", 5: "region_inspection",
    6: "superficie_totale", 7: "type_exploitation", 8: "nb_unites", 9: "nb_cultures",
    10: "prenom", 11: "nom", 12: "telephone", 13: "id_national", 14: "genre", 15: "annee_naissance",
    16: "proprietaire_prenom", 17: "proprietaire_nom", 18: "proprietaire_telephone",
    19: "proprietaire_id_national", 20: "proprietaire_genre",
    21: "travailleurs_permanents", 22: "travailleurs_temporaires",
    23: "inspecteur", 24: "inspection_annee", 25: "inspection_mois", 26: "inspection_jour",
}
COLS_PRODUIT = {1: "id", 2: "produit", 3: "variete", 4: "superficie_certifiee", 5: "estimation_recolte",
                6: "recolte_precedente", 7: "vendu_precedent"}
COLS_UNITE = {1: "id", 2: "id_unite", 3: "superficie", 4: "latitude", 5: "longitude"}

# colonnes obligatoires du modèle (astérisque simple)
OBLIGATOIRES_EXPLOITATION = ["id", "village", "district", "superficie_totale", "type_exploitation",
                             "nb_unites", "prenom", "nom", "genre", "annee_naissance",
                             "travailleurs_permanents", "travailleurs_temporaires", "inspecteur",
                             "inspection_annee", "inspection_mois", "inspection_jour"]
OBLIGATOIRES_PRODUIT = ["id", "produit", "superficie_certifiee", "estimation_recolte", "recolte_precedente",
                        "vendu_precedent"]
OBLIGATOIRES_UNITE = ["id", "id_unite", "superficie"]

LIBELLES = {
    "id": "Identifiant exploitation", "id_national_exploitation": "Identifiant national exploitation",
    "village": "Village", "district": "District", "region_inspection": "Région d'inspection",
    "superficie_totale": "Superficie totale (ha)", "type_exploitation": "Type d'exploitation",
    "nb_unites": "Nb unités déclarées", "nb_cultures": "Nb cultures certifiées",
    "prenom": "Prénom", "nom": "Nom", "telephone": "Téléphone", "id_national": "N° identification nationale",
    "genre": "Genre", "annee_naissance": "Année de naissance",
    "proprietaire_prenom": "Propriétaire - prénom", "proprietaire_nom": "Propriétaire - nom",
    "proprietaire_telephone": "Propriétaire - téléphone",
    "proprietaire_id_national": "Propriétaire - n° identification", "proprietaire_genre": "Propriétaire - genre",
    "travailleurs_permanents": "Travailleurs permanents", "travailleurs_temporaires": "Travailleurs temporaires",
    "inspecteur": "Inspecteur interne", "inspection_annee": "Année inspection", "inspection_mois": "Mois inspection",
    "inspection_jour": "Jour inspection", "date_inspection": "Date d'inspection",
    "produit": "Produit certifié", "variete": "Variété", "superficie_certifiee": "Superficie certifiée (ha)",
    "estimation_recolte": "Estimation récolte (kg)", "recolte_precedente": "Récolte année précédente (kg)",
    "vendu_precedent": "Vendu au groupe année précédente (kg)",
    "id_unite": "Identifiant unité agricole", "superficie": "Superficie unité (ha)",
    "latitude": "Latitude", "longitude": "Longitude",
    "membre": "Membre", "nb_unites_reel": "Nb unités (onglet 3)", "superficie_unites": "Superficie unités (ha)",
    "rendement_estime": "Rendement estimé (kg/ha)", "rendement_precedent": "Rendement année précédente (kg/ha)",
    "evolution_recolte": "Évolution récolte", "part_vendue": "Part vendue au groupe",
    "plus_grande_unite": "Plus grande unité", "ligne_excel": "Ligne Excel",
}

NON_RENSEIGNE = {"", "non disponible", "nd", "n/a", "na", "-", "none", "nan"}
ERREUR, AVERTISSEMENT = "Erreur", "Avertissement"
RDT_MIN, RDT_MAX = 200, 2000          # rendement plausible (kg/ha)
EVOLUTION_MAX = 0.5                   # ±50 % d'une année sur l'autre
# zone géographique plausible (Côte d'Ivoire) pour repérer les inversions de signe / de lat-long
LAT_MIN, LAT_MAX, LON_MIN, LON_MAX = 4.0, 11.0, -9.0, -2.0

_TEXTE_E = ["id", "id_national_exploitation", "village", "district", "region_inspection", "type_exploitation",
            "prenom", "nom", "telephone", "id_national", "genre", "proprietaire_prenom", "proprietaire_nom",
            "proprietaire_telephone", "proprietaire_id_national", "proprietaire_genre", "inspecteur"]
_NOMBRE_E = ["superficie_totale", "nb_unites", "nb_cultures", "annee_naissance", "travailleurs_permanents",
             "travailleurs_temporaires", "inspection_annee", "inspection_mois", "inspection_jour"]


def _texte(s: pd.Series) -> pd.Series:
    """Texte nettoyé (espaces superflus retirés) ; « Non disponible » et vides -> manquant."""
    t = s.astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
    return t.mask(t.str.lower().isin(NON_RENSEIGNE))


def _nombre(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype("string").str.strip().str.replace(",", ".", regex=False), errors="coerce")


def _completer(df: pd.DataFrame, cols: dict[int, str]) -> pd.DataFrame:
    df = df.copy()
    for c in cols.values():
        if c not in df:
            df[c] = pd.NA
    return df[list(cols.values()) + (["ligne_excel"] if "ligne_excel" in df else [])]


def preparer_exploitations(df: pd.DataFrame) -> pd.DataFrame:
    df = _completer(df, COLS_EXPLOITATION)
    for c in _TEXTE_E:
        df[c] = _texte(df[c])
    for c in _NOMBRE_E:
        df[c] = _nombre(df[c])
    df["id"] = df["id"].str.upper()
    df = df[df["id"].notna()].reset_index(drop=True)
    df["membre"] = (df["prenom"].fillna("") + " " + df["nom"].fillna("")).str.strip()
    df["date_inspection"] = pd.to_datetime(
        pd.DataFrame({"year": df["inspection_annee"], "month": df["inspection_mois"], "day": df["inspection_jour"]}),
        errors="coerce")
    return df


def preparer_produits(df: pd.DataFrame) -> pd.DataFrame:
    df = _completer(df, COLS_PRODUIT)
    for c in ("id", "produit", "variete"):
        df[c] = _texte(df[c])
    for c in ("superficie_certifiee", "estimation_recolte", "recolte_precedente", "vendu_precedent"):
        df[c] = _nombre(df[c])
    df["id"] = df["id"].str.upper()
    return df[df["id"].notna()].reset_index(drop=True)


def preparer_unites(df: pd.DataFrame) -> pd.DataFrame:
    df = _completer(df, COLS_UNITE)
    for c in ("id", "id_unite"):
        df[c] = _texte(df[c]).str.upper()
    for c in ("superficie", "latitude", "longitude"):
        df[c] = _nombre(df[c])
    df = df[df["id"].notna() | df["id_unite"].notna()].reset_index(drop=True)
    plus_grande = df.groupby("id")["superficie"].transform("max")
    df["plus_grande_unite"] = df["superficie"].eq(plus_grande) & ~df.duplicated(["id", "superficie"])
    return df


def consolider(exp: pd.DataFrame, prod: pd.DataFrame, uni: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par exploitation : membre, produit certifié (premier produit si plusieurs),
    unités agricoles (nombre, superficie, coordonnées de la plus grande) et indicateurs calculés."""
    p = prod.drop_duplicates("id").drop(columns="ligne_excel", errors="ignore")
    u = uni[uni["id"].notna()]
    agg_u = u.groupby("id").agg(nb_unites_reel=("id_unite", "size"), superficie_unites=("superficie", "sum"))
    gps = u[u["plus_grande_unite"]].drop_duplicates("id").set_index("id")[["latitude", "longitude"]]
    out = (exp.merge(p, on="id", how="left")
           .merge(agg_u, left_on="id", right_index=True, how="left")
           .merge(gps, left_on="id", right_index=True, how="left"))
    out["nb_unites_reel"] = out["nb_unites_reel"].fillna(0).astype(int)
    sup = out["superficie_certifiee"].where(out["superficie_certifiee"] > 0)
    out["rendement_estime"] = out["estimation_recolte"] / sup
    out["rendement_precedent"] = out["recolte_precedente"] / sup
    prec = out["recolte_precedente"].where(out["recolte_precedente"] > 0)
    out["evolution_recolte"] = out["estimation_recolte"] / prec - 1
    out["part_vendue"] = out["vendu_precedent"] / prec
    return out


# ---------------------------------------------------------------------------------------- contrôles
def _anomalie(rows: list, gravite: str, controle: str, ids, details) -> None:
    for i, d in zip(ids, details):
        rows.append({"Gravité": gravite, "Contrôle": controle, "Identifiant": i, "Détail": d})


def controler(exp: pd.DataFrame, prod: pd.DataFrame, uni: pd.DataFrame,
              consolide: pd.DataFrame | None = None) -> pd.DataFrame:
    """Liste des anomalies : Gravité (Erreur / Avertissement), Contrôle, Identifiant, Détail."""
    c = consolide if consolide is not None else consolider(exp, prod, uni)
    rows: list[dict] = []

    # --- identifiants et liens entre onglets
    for nom, df, col in (("exploitations", exp, "id"), ("produits", prod, "id"), ("unités agricoles", uni, "id_unite")):
        dup = df[df[col].notna() & df[col].duplicated(keep=False)]
        if nom == "produits":  # plusieurs produits par exploitation : seul le couple id + produit doit être unique
            dup = df[df.duplicated(["id", "produit"], keep=False)]
        _anomalie(rows, ERREUR, f"Identifiant en double ({nom})", dup[col].drop_duplicates(),
                  [f"{int((df[col] == v).sum())} lignes" for v in dup[col].drop_duplicates()])
    ids_e, ids_p, ids_u = set(exp["id"]), set(prod["id"]), set(uni["id"].dropna())
    _anomalie(rows, ERREUR, "Exploitation sans produit certifié (onglet 2)", sorted(ids_e - ids_p),
              ["absente de l'onglet 2"] * len(ids_e - ids_p))
    _anomalie(rows, ERREUR, "Exploitation sans unité agricole (onglet 3)", sorted(ids_e - ids_u),
              ["absente de l'onglet 3"] * len(ids_e - ids_u))
    _anomalie(rows, ERREUR, "Produit d'une exploitation inconnue (onglet 2)", sorted(ids_p - ids_e),
              ["absente de l'onglet 1"] * len(ids_p - ids_e))
    _anomalie(rows, ERREUR, "Unité d'une exploitation inconnue (onglet 3)", sorted(ids_u - ids_e),
              ["absente de l'onglet 1"] * len(ids_u - ids_e))

    # --- champs obligatoires
    for nom, df, cols in (("onglet 1", exp, OBLIGATOIRES_EXPLOITATION), ("onglet 2", prod, OBLIGATOIRES_PRODUIT),
                          ("onglet 3", uni, OBLIGATOIRES_UNITE)):
        for col in cols:
            vides = df[df[col].isna()]
            if len(vides):
                _anomalie(rows, ERREUR, f"Champ obligatoire vide ({nom}) : {LIBELLES[col]}",
                          vides["id"].fillna(""), [""] * len(vides))

    # --- valeurs du membre
    g = exp[exp["genre"].notna() & ~exp["genre"].str.lower().isin({"homme", "femme", "male", "female"})]
    _anomalie(rows, ERREUR, "Genre non reconnu", g["id"], g["genre"])
    annee_ref = exp["date_inspection"].dt.year.fillna(pd.Timestamp.today().year)
    age = annee_ref - exp["annee_naissance"]
    a = exp[(age < 18) | (age > 100)]
    _anomalie(rows, ERREUR, "Âge improbable (moins de 18 ans ou plus de 100 ans)", a["id"],
              [f"né en {int(v)}" for v in a["annee_naissance"]])
    freq = exp["annee_naissance"].value_counts()
    if len(freq) >= 2 and freq.iloc[0] >= 1.5 * freq.iloc[1] and freq.iloc[0] >= max(10, 0.03 * len(exp)):
        annee = int(freq.index[0])
        rows.append({"Gravité": AVERTISSEMENT, "Contrôle": "Année de naissance anormalement fréquente",
                     "Identifiant": "", "Détail": f"{int(freq.iloc[0])} membres nés en {annee} "
                     f"(année suivante : {int(freq.iloc[1])}) : valeur par défaut saisie à la place de "
                     "l'année réelle ?"})
    cult = exp[exp["nb_cultures"] > 10]
    if len(cult) > max(20, 0.2 * len(exp)):  # erreur systématique : une seule ligne
        valeurs = ", ".join(str(int(v)) for v in sorted(cult["nb_cultures"].unique())[:5])
        rows.append({"Gravité": AVERTISSEMENT, "Contrôle": "Nombre de cultures certifiées improbable (une année ?)",
                     "Identifiant": "", "Détail": f"{len(cult)} exploitations sur {len(exp)} ont une valeur "
                     f"supérieure à 10 ({valeurs}) : la colonne 9 semble contenir une année, pas un nombre "
                     "de cultures."})
    else:
        _anomalie(rows, AVERTISSEMENT, "Nombre de cultures certifiées improbable (une année ?)", cult["id"],
                  [f"valeur : {int(v)}" for v in cult["nb_cultures"]])
    d = exp[exp["date_inspection"].isna() & exp["inspection_annee"].notna()]
    _anomalie(rows, ERREUR, "Date d'inspection invalide", d["id"],
              [f"{v.inspection_jour}/{v.inspection_mois}/{v.inspection_annee}" for v in d.itertuples()])

    # --- superficies et unités
    s = c[c["superficie_certifiee"] > c["superficie_totale"] + 1e-6]
    _anomalie(rows, ERREUR, "Superficie certifiée supérieure à la superficie totale", s["id"],
              [f"{v.superficie_certifiee:g} ha > {v.superficie_totale:g} ha" for v in s.itertuples()])
    s = c[c["superficie_unites"] > c["superficie_totale"] + 1e-6]
    _anomalie(rows, ERREUR, "Unités agricoles plus grandes que l'exploitation", s["id"],
              [f"{v.superficie_unites:g} ha > {v.superficie_totale:g} ha" for v in s.itertuples()])
    n = c[c["nb_unites"].notna() & (c["nb_unites"] != c["nb_unites_reel"]) & c["id"].isin(ids_u)]
    _anomalie(rows, ERREUR, "Nombre d'unités déclaré ≠ unités de l'onglet 3", n["id"],
              [f"déclaré {int(v.nb_unites)}, trouvé {v.nb_unites_reel}" for v in n.itertuples()])

    # --- volumes et rendements
    v = c[c["vendu_precedent"] > c["recolte_precedente"]]
    _anomalie(rows, ERREUR, "Volume vendu supérieur à la récolte de l'année précédente", v["id"],
              [f"{x.vendu_precedent:,.0f} kg > {x.recolte_precedente:,.0f} kg".replace(",", " ")
               for x in v.itertuples()])
    r = c[(c["rendement_estime"] < RDT_MIN) | (c["rendement_estime"] > RDT_MAX)]
    _anomalie(rows, AVERTISSEMENT, f"Rendement estimé hors plage ({RDT_MIN}-{RDT_MAX} kg/ha)", r["id"],
              [f"{x:,.0f} kg/ha".replace(",", " ") for x in r["rendement_estime"]])
    e = c[c["evolution_recolte"].abs() > EVOLUTION_MAX]
    _anomalie(rows, AVERTISSEMENT, f"Récolte estimée très différente de l'an passé (±{EVOLUTION_MAX:.0%})",
              e["id"], [f"{x:+.0%}" for x in e["evolution_recolte"]])

    # --- coordonnées GPS
    sans = uni[uni["plus_grande_unite"] & (uni["latitude"].isna() | uni["longitude"].isna())]
    _anomalie(rows, ERREUR, "Plus grande unité sans coordonnées GPS", sans["id_unite"], [""] * len(sans))
    hors = uni[uni["latitude"].notna() & uni["longitude"].notna()
               & ~(uni["latitude"].between(LAT_MIN, LAT_MAX) & uni["longitude"].between(LON_MIN, LON_MAX))]
    _anomalie(rows, ERREUR, "Coordonnées hors de la zone attendue (signe ou inversion lat/long ?)",
              hors["id_unite"], [f"lat {x.latitude}, long {x.longitude}" for x in hors.itertuples()])
    dup = uni[uni["latitude"].notna() & uni.duplicated(["latitude", "longitude"], keep=False)]
    _anomalie(rows, AVERTISSEMENT, "Mêmes coordonnées pour plusieurs unités", dup["id_unite"],
              [f"lat {x.latitude}, long {x.longitude}" for x in dup.itertuples()])

    out = pd.DataFrame(rows, columns=["Gravité", "Contrôle", "Identifiant", "Détail"])
    return out.sort_values(["Gravité", "Contrôle", "Identifiant"], kind="stable").reset_index(drop=True)


def completude(exp: pd.DataFrame) -> pd.DataFrame:
    """Taux de remplissage de chaque colonne de l'onglet 1 (« Non disponible » = non rempli)."""
    cols = [c for c in COLS_EXPLOITATION.values() if c != "id"]
    n = len(exp)
    out = pd.DataFrame({
        "Colonne": [LIBELLES[c] for c in cols],
        "Obligatoire": ["Oui" if c in OBLIGATOIRES_EXPLOITATION else "" for c in cols],
        "Remplies": [int(exp[c].notna().sum()) for c in cols],
    })
    out["Manquantes"] = n - out["Remplies"]
    out["Taux de remplissage"] = out["Remplies"] / n if n else 0.0
    return out


# ---------------------------------------------------------------------------------------- synthèses
def synthese(consolide: pd.DataFrame, par: str) -> pd.DataFrame:
    """Totaux par village, district, inspecteur… (par = nom interne de colonne)."""
    c = consolide.assign(_femme=consolide["genre"].str.lower().isin({"femme", "female"}),
                         _cle=consolide[par].fillna("(non renseigné)"))
    out = (c.groupby("_cle")
           .agg(Membres=("id", "size"), Femmes=("_femme", "sum"), Unites=("nb_unites_reel", "sum"),
                Superficie_totale=("superficie_totale", "sum"), Superficie_certifiee=("superficie_certifiee", "sum"),
                Estimation_kg=("estimation_recolte", "sum"), Recolte_prec_kg=("recolte_precedente", "sum"),
                Vendu_prec_kg=("vendu_precedent", "sum"))
           .reset_index(names=LIBELLES.get(par, par)))
    out["Rendement_kg_ha"] = out["Estimation_kg"] / out["Superficie_certifiee"].where(out["Superficie_certifiee"] > 0)
    return out.sort_values("Membres", ascending=False, kind="stable").reset_index(drop=True)


@dataclass
class Indicateurs:
    membres: int
    femmes: int
    unites: int
    superficie_totale: float
    superficie_certifiee: float
    estimation_kg: float
    recolte_prec_kg: float
    vendu_prec_kg: float
    erreurs: int
    avertissements: int


def indicateurs(consolide: pd.DataFrame, uni: pd.DataFrame, anomalies: pd.DataFrame) -> Indicateurs:
    return Indicateurs(
        membres=len(consolide), femmes=int(consolide["genre"].str.lower().isin({"femme", "female"}).sum()),
        unites=len(uni), superficie_totale=float(consolide["superficie_totale"].sum()),
        superficie_certifiee=float(consolide["superficie_certifiee"].sum()),
        estimation_kg=float(consolide["estimation_recolte"].sum()),
        recolte_prec_kg=float(consolide["recolte_precedente"].sum()),
        vendu_prec_kg=float(consolide["vendu_precedent"].sum()),
        erreurs=int((anomalies["Gravité"] == ERREUR).sum()),
        avertissements=int((anomalies["Gravité"] == AVERTISSEMENT).sum()))
