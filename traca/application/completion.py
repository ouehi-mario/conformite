"""Complète un registre OCEAN selon la référence (REFERENCE_REGISTRE_OCEAN.xlsx).

Pour chaque onglet de la référence puis chaque colonne : déjà présente dans le registre → on n'y
touche pas ; absente → ajoutée (en-tête de la référence) et remplie selon traca.domaine.completion.
Le registre source n'est pas modifié : le résultat est une copie."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from traca.domaine.completion import (SRC_FT, SRC_OCEAN, SRC_RA, Referentiels, colonnes_manquantes,
                                      completer_plantations, completer_planteurs, norm)
from traca.domaine.conformite import cle_exacte
from traca.infrastructure import fichiers
from traca.infrastructure.excel.ajout_colonnes import NouvelleColonne, ajouter_colonnes
from traca.infrastructure.excel.conformite import lire_onglets, trouver_colonne, trouver_onglet
from traca.infrastructure.excel.feuilles import noms_onglets
from traca.infrastructure.excel.format_reference import remplir_reference
from traca.infrastructure.excel.remplacement_cellules import remplacer_cellules
from openpyxl.utils import get_column_letter

REFERENCE_DEFAUT = fichiers.RACINE / "REFERENCE_REGISTRE_OCEAN.xlsx"
ONGLET_PLANTATIONS, ONGLET_PLANTEURS = "Per farm", "Per farmer"
# Colonnes déjà présentes dont les valeurs sont REMPLACÉES par celles des référentiels (FT, sinon RA).
REMPLACEMENTS = {ONGLET_PLANTATIONS: ("Aire (Ha)", "Rendement moyen (kg/ha)", "Estimation moyenne (kg)")}
REMPLACEE = "Remplacée (FT, sinon RA)"


def _octets(source: bytes | str | Path) -> bytes:
    return source if isinstance(source, bytes) else Path(source).read_bytes()


def fichiers_reference() -> list[Path]:
    return fichiers.fichiers_reference_ocean()


def lire_reference(reference: bytes | str | Path) -> dict[str, list[str]]:
    """{onglet: en-têtes (ligne 1)} de la référence."""
    data = _octets(reference)
    titres = noms_onglets(data)
    feuilles = lire_onglets(data, {t: 1 for t in titres})
    return {t: [c for c in f.tableau.columns if not (len(str(c)) <= 3 and str(c).isalpha() and str(c).isupper())]
            for t, f in feuilles.items()}


def _colonne(df: pd.DataFrame, *candidats: str) -> str | None:
    for c in candidats:
        try:
            return trouver_colonne(df.columns, c)
        except ValueError:
            continue
    return None


def lire_referentiels(ft: bytes | str | Path | None, ra: bytes | str | Path | None) -> Referentiels:
    refs = Referentiels()
    if ft is not None:
        f = lire_onglets(_octets(ft), {"Producteurs": 3, "Plantations": 1})
        prod, pl = f["Producteurs"].tableau, f["Plantations"].tableau
        refs.ft_planteurs = {cle_exacte(v) for v in prod[trouver_colonne(prod.columns, "CODE DES MEMBRES")]} - {""}
        c = {k: _colonne(pl, v) for k, v in {"code": "CODE PLANTATION", "superficie": "SUPERFICIE",
                                             "rendement": "rendement moyen", "estimation": "Estimaion",
                                             "latitude": "LATITUDE", "longitude": "LONDITUDE"}.items()}
        for _, row in pl.iterrows():
            k = cle_exacte(row[c["code"]])
            if k:
                refs.ft_plantations[k] = {n: (row[col] if col else None) for n, col in c.items() if n != "code"}
    if ra is not None:
        r = lire_onglets(_octets(ra), {"1. l'exploitation agricole": 2, "2. Produit agricole certifié": 2,
                                       "3. Unité agricole": 2})
        e = r["1. l'exploitation agricole"].tableau
        refs.ra_planteurs = {cle_exacte(v) for v in e[trouver_colonne(e.columns, "1. Identifiant interne")]} - {""}
        p = r["2. Produit agricole certifié"].tableau
        cp, cs, ce = (trouver_colonne(p.columns, x) for x in ("1. Identifiant interne", "4, Superficie",
                                                              "5. Estimation totale"))
        for _, row in p.iterrows():
            k = cle_exacte(row[cp])
            if not k:
                continue
            d = refs.ra_produits.setdefault(k, {"superficie": None, "estimation": None})
            for n, col in (("superficie", cs), ("estimation", ce)):
                v = pd.to_numeric(row[col], errors="coerce")
                if pd.notna(v):
                    d[n] = (d[n] or 0) + float(v)
        u = r["3. Unité agricole"].tableau
        cu, la, lo = (trouver_colonne(u.columns, x) for x in ("2. Identifiant d'unite agricole", "4. Latitude",
                                                              "5. Longitude"))
        for _, row in u.iterrows():
            k = cle_exacte(row[cu])
            if k:
                refs.ra_unites[k] = {"latitude": row[la], "longitude": row[lo]}
    return refs


def apercu(registre: bytes | str | Path, onglets: list[str]) -> dict[str, pd.DataFrame]:
    """{onglet de la référence: tableau du registre (index = ligne Excel)} pour les onglets trouvés."""
    data = _octets(registre)
    titres = noms_onglets(data)
    trouves = {}
    for t in onglets:
        try:
            trouves[t] = trouver_onglet(titres, t)
        except ValueError:
            continue
    feuilles = lire_onglets(data, {t: 1 for t in trouves})
    return {t: f.tableau for t, f in feuilles.items()}


def au_format_reference(registre: bytes | str | Path, reference: bytes | str | Path) -> tuple[bytes, pd.DataFrame]:
    """Nouveau registre au format de la référence : pour chaque onglet de la référence, les lignes du registre
    (traité) sous les seules colonnes de la référence, dans son ordre. Les colonnes propres au registre
    (ex. IN RA, colonne B sans en-tête) ne sont pas reprises. Renvoie (classeur, bilan par onglet)."""
    data, ref_data = _octets(registre), _octets(reference)
    ref = lire_reference(ref_data)
    titres_ref = noms_onglets(ref_data)
    tables = apercu(data, list(ref))
    sortie, bilan = {}, []
    for t, entetes in ref.items():
        tab = tables.get(t)
        if tab is None:
            bilan.append({"Onglet": t, "Lignes": 0, "Colonnes de la référence": len(entetes),
                          "Colonnes vides (absentes du registre)": ", ".join(entetes),
                          "Colonnes du registre non reprises": ""})
            continue
        par_norm = {norm(c): c for c in tab.columns}
        df = pd.DataFrame({h: (tab[par_norm[norm(h)]] if norm(h) in par_norm else None) for h in entetes},
                          index=tab.index)
        df = df[df.notna().any(axis=1)]
        sortie[trouver_onglet(titres_ref, t)] = df
        reprises = {par_norm[norm(h)] for h in entetes if norm(h) in par_norm}
        bilan.append({"Onglet": t, "Lignes": len(df), "Colonnes de la référence": len(entetes),
                      "Colonnes vides (absentes du registre)": ", ".join(h for h in entetes if norm(h) not in par_norm),
                      "Colonnes du registre non reprises": ", ".join(str(c) for c in tab.columns if c not in reprises)})
    return remplir_reference(ref_data, sortie), pd.DataFrame(bilan)


@dataclass
class ResultatCompletion:
    fichier: bytes
    rapport: pd.DataFrame   # une ligne par colonne de la référence


def _egal(a, b) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return str(a).strip() == str(b).strip()


def _plantations(feuilles: dict) -> tuple[pd.DataFrame, str | None, str | None]:
    f = feuilles.get(ONGLET_PLANTATIONS)
    pl = f.tableau if f is not None else pd.DataFrame()
    if not len(pl.columns):
        return pl, None, None
    return pl, _colonne(pl, "Code Producteur"), _colonne(pl, "Code Plantation")


def completer(registre: bytes | str | Path, reference: bytes | str | Path,
              ft: bytes | str | Path | None = None, ra: bytes | str | Path | None = None,
              remplacements: dict[str, tuple[str, ...]] | None = None) -> ResultatCompletion:
    """remplacements : {onglet: colonnes déjà présentes à remplacer par les valeurs FT/RA} (REMPLACEMENTS
    pour le traitement validé ; aucun par défaut). Les remplacements sont faits avant la complétion :
    les colonnes ajoutées à « Per farmer » sont donc calculées sur les valeurs remplacées."""
    data = _octets(registre)
    ref = lire_reference(reference)
    refs = lire_referentiels(ft, ra)
    titres = noms_onglets(data)
    exacts = {}
    for t in ref:
        try:
            exacts[t] = trouver_onglet(titres, t)
        except ValueError:
            exacts[t] = None
    feuilles = lire_onglets(data, {t: 1 for t in ref if exacts[t]})

    # 1. remplacement des valeurs (colonnes présentes) par celles des référentiels
    remplacees: dict[tuple[str, str], dict] = {}
    cellules: dict[str, dict[str, object]] = {}
    pl, pl_planteur, pl_code = _plantations(feuilles)
    for t, colonnes in (remplacements or {}).items():
        if norm(t) != norm(ONGLET_PLANTATIONS) or t not in feuilles or not (pl_planteur and pl_code):
            continue
        for c in colonnes:
            try:
                nom = trouver_colonne(pl.columns, c)
            except ValueError:
                continue
            lettre = get_column_letter(list(pl.columns).index(nom) + 1)
            col = completer_plantations(c, pl, pl_code, pl_planteur, refs)
            modifiees = {l: v for l, v in col.valeurs.items() if not _egal(pl.at[l, nom], v)}
            cellules.setdefault(exacts[t], {}).update({f"{lettre}{l}": v for l, v in modifiees.items()})
            remplacees[(t, norm(c))] = {"col": col, "modifiees": len(modifiees), "lignes": len(pl)}
    if cellules:
        data = remplacer_cellules(data, cellules)
        feuilles = lire_onglets(data, {t: 1 for t in ref if exacts[t]})
        pl, pl_planteur, pl_code = _plantations(feuilles)

    # 2. complétion : colonnes de la référence absentes du registre
    rapport, ajouts = [], {}
    for t, entetes in ref.items():
        if not exacts[t]:
            rapport += [{"Onglet": t, "Colonne de la référence": c, "Statut": "Onglet absent du registre : non traité"}
                        for c in entetes]
            continue
        tab = feuilles[t].tableau
        manquantes = set(colonnes_manquantes(entetes, list(tab.columns)))
        for c in entetes:
            if (t, norm(c)) in remplacees:
                r = remplacees[(t, norm(c))]
                src = pd.Series(list(r["col"].sources.values()), dtype=object)
                rapport.append({
                    "Onglet": exacts[t], "Colonne de la référence": c, "Statut": REMPLACEE,
                    "Règle": r["col"].regle + " ; sans valeur dans les référentiels : valeur d'origine gardée",
                    "Cellules remplies": len(r["col"].valeurs), "Valeurs modifiées": r["modifiees"],
                    "Lignes sans valeur": r["lignes"] - len(r["col"].valeurs),
                    "dont FT": int((src == SRC_FT).sum()), "dont RA": int((src == SRC_RA).sum())})
                continue
            if c not in manquantes:
                rapport.append({"Onglet": exacts[t], "Colonne de la référence": c, "Statut": "Déjà présente : inchangée"})
                continue
            if norm(t) == norm(ONGLET_PLANTEURS) and pl_planteur:
                code = _colonne(tab, "Farmer Code", "Code Producteur", "Code planteur")
                col = completer_planteurs(c, tab, code, pl, pl_planteur, pl_code, refs)
            elif norm(t) == norm(ONGLET_PLANTATIONS) and pl_planteur and pl_code:
                col = completer_plantations(c, tab, pl_code, pl_planteur, refs)
            else:
                col = None
            valeurs = col.valeurs if col else {}
            sources = pd.Series(list(col.sources.values()) if col else [], dtype=object)
            ajouts.setdefault(exacts[t], []).append(NouvelleColonne(c, valeurs))
            rapport.append({
                "Onglet": exacts[t], "Colonne de la référence": c, "Statut": "Ajoutée",
                "Règle": col.regle if col else "Pas de règle : colonne laissée vide",
                "Cellules remplies": len(valeurs), "Lignes sans valeur": len(tab) - len(valeurs),
                "dont FT": int((sources == SRC_FT).sum()) if len(sources) else 0,
                "dont RA": int((sources == SRC_RA).sum()) if len(sources) else 0,
                "dont FT et RA": int((sources == "FT et RA").sum()) if len(sources) else 0,
                "dont Per farm": int((sources == SRC_OCEAN).sum()) if len(sources) else 0})
    cols = ["Onglet", "Colonne de la référence", "Statut", "Règle", "Cellules remplies", "Valeurs modifiées",
            "Lignes sans valeur",
            "dont FT", "dont RA", "dont FT et RA", "dont Per farm"]
    return ResultatCompletion(ajouter_colonnes(data, ajouts), pd.DataFrame(rapport).reindex(columns=cols))
