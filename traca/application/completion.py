"""Complète un registre OCEAN selon la référence (REFERENCE_REGISTRE_OCEAN.xlsx).

Pour chaque onglet de la référence puis chaque colonne : déjà présente dans le registre → on n'y
touche pas ; absente → ajoutée (en-tête de la référence) et remplie selon traca.domaine.completion.
Le registre source n'est pas modifié : le résultat est une copie."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from traca.domaine.completion import (SRC_CALCUL, SRC_FT, SRC_OCEAN, SRC_RA, Colonne, Referentiels, colonne_vide,
                                      colonnes_manquantes, completer_plantations, completer_planteurs,
                                      estimation_aire_rendement)
from traca.domaine.conformite import cle_exacte
from traca.domaine.entetes import canon, norm, synonymes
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
AJOUTEE = "Ajoutée"
REMPLIE = "Présente mais vide : remplie"
RECALCULEE = "Recalculée (somme de Per farm)"
# Colonnes de « Per farmer » recalculées quand la colonne de « Per farm » dont elles dépendent a été remplacée.
RECALCULS = {"Total area (ha)": "Aire (Ha)"}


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
    """Première colonne trouvée parmi les candidats et leurs équivalents français / anglais."""
    for c in candidats:
        try:
            return trouver_colonne(df.columns, *synonymes(c))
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
        # « 4. Superficie… » s'écrit aussi « 4, Superficie… » selon les registres RA
        cp = trouver_colonne(p.columns, "1. Identifiant interne")
        cs = trouver_colonne(p.columns, "4. Superficie", "4, Superficie")
        ce = trouver_colonne(p.columns, "5. Estimation totale", "5, Estimation totale")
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
        cpu = trouver_colonne(u.columns, "1. Identifiant interne")
        csu = _colonne(u, "3. Superficie de l'unite", "3, Superficie de l'unite")
        for _, row in u.iterrows():
            k = cle_exacte(row[cu])
            if k:
                refs.ra_unites[k] = {"latitude": row[la], "longitude": row[lo],
                                     "superficie": row[csu] if csu else None, "planteur": cle_exacte(row[cpu])}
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
        par_norm = {canon(c): c for c in tab.columns}  # « Farm Code » remplit « Code Plantation », etc.
        df = pd.DataFrame({h: (tab[par_norm[canon(h)]] if canon(h) in par_norm else None) for h in entetes},
                          index=tab.index)
        df = df[df.notna().any(axis=1)]
        sortie[trouver_onglet(titres_ref, t)] = df
        reprises = {par_norm[canon(h)] for h in entetes if canon(h) in par_norm}
        bilan.append({"Onglet": t, "Lignes": len(df), "Colonnes de la référence": len(entetes),
                      "Colonnes vides (absentes du registre)": ", ".join(h for h in entetes if canon(h) not in par_norm),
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


# Superficie utilisée pour l'estimation (estimation = superficie × rendement moyen, règle validée le 22/12/2026)
_SUPERFICIES = {ONGLET_PLANTATIONS: "Aire (Ha)", ONGLET_PLANTEURS: "Total area (ha)"}


def _estimation(onglet: str, colonne: str, tableau: pd.DataFrame, col: Colonne) -> Colonne:
    """Pour la colonne Estimation : superficie × rendement de chaque ligne, avec les valeurs du fichier
    complété (`tableau`) ; `col` (FT, RA ou Per farm) ne sert que pour une ligne sans l'une des deux."""
    sup = next((s for o, s in _SUPERFICIES.items() if norm(o) == norm(onglet)), None)
    if sup is None or not canon(colonne).startswith("estimation moyenne"):
        return col
    ca, cr = _colonne(tableau, sup), _colonne(tableau, "Rendement moyen (kg/ha)")
    return col if ca is None or cr is None else estimation_aire_rendement(tableau, ca, cr, col)


def _reporter(tableau: pd.DataFrame, colonne: str, valeurs: dict) -> None:
    """Reporte dans `tableau` les valeurs écrites dans le fichier (pour les colonnes calculées ensuite)."""
    if colonne not in tableau.columns:
        tableau[colonne] = None
    tableau[colonne] = tableau[colonne].astype(object)
    for ligne, v in valeurs.items():
        tableau.at[ligne, colonne] = v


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
    pl_maj = pl.copy()  # Per farm avec les valeurs remplacées (l'estimation est calculée dessus)
    for t, colonnes in (remplacements or {}).items():
        if norm(t) != norm(ONGLET_PLANTATIONS) or t not in feuilles or not (pl_planteur and pl_code):
            continue
        for c in colonnes:
            nom = _colonne(pl, c)
            if nom is None:
                continue
            lettre = get_column_letter(list(pl.columns).index(nom) + 1)
            col = _estimation(t, c, pl_maj, completer_plantations(c, pl, pl_code, pl_planteur, refs))
            _reporter(pl_maj, nom, col.valeurs)
            modifiees = {l: v for l, v in col.valeurs.items() if not _egal(pl.at[l, nom], v)}
            cellules.setdefault(exacts[t], {}).update({f"{lettre}{l}": v for l, v in modifiees.items()})
            remplacees[(t, canon(c))] = {"col": col, "modifiees": len(modifiees), "lignes": len(pl)}
    if cellules:
        data = remplacer_cellules(data, cellules)
        feuilles = lire_onglets(data, {t: 1 for t in ref if exacts[t]})
        pl, pl_planteur, pl_code = _plantations(feuilles)

    # 2. complétion : colonnes de la référence absentes du registre, ou présentes mais entièrement vides.
    # « Per farm » est traité d'abord ; ses valeurs calculées sont reportées dans `pl`, pour que
    # « Per farmer » soit calculé sur les plantations complétées.
    rapport, ajouts, remplissages = [], {}, {}
    pl = pl.copy()
    for t, entetes in ref.items():
        if not exacts[t]:
            rapport += [{"Onglet": t, "Colonne de la référence": c, "Statut": "Onglet absent du registre : non traité"}
                        for c in entetes]
            continue
        tab = feuilles[t].tableau
        # valeurs du fichier complété, au fur et à mesure (l'estimation est calculée sur l'aire et le rendement)
        cour = pl if norm(t) == norm(ONGLET_PLANTATIONS) else tab.copy()
        manquantes = set(colonnes_manquantes(entetes, list(tab.columns)))
        for c in entetes:
            if (t, canon(c)) in remplacees:
                r = remplacees[(t, canon(c))]
                src = pd.Series(list(r["col"].sources.values()), dtype=object)
                rapport.append({
                    "Onglet": exacts[t], "Colonne de la référence": c, "Statut": REMPLACEE,
                    "Règle": r["col"].regle + " ; sans valeur dans les référentiels : valeur d'origine gardée",
                    "Cellules remplies": len(r["col"].valeurs), "Valeurs modifiées": r["modifiees"],
                    "Lignes sans valeur": r["lignes"] - len(r["col"].valeurs),
                    "dont FT": int((src == SRC_FT).sum()), "dont RA": int((src == SRC_RA).sum()),
                    "dont superficie × rendement": int((src == SRC_CALCUL).sum())})
                continue
            existante = None
            if c not in manquantes:
                existante = _colonne(tab, c)
                source = next((s for k, s in RECALCULS.items() if canon(k) == canon(c)), None)
                if (existante is not None and norm(t) == norm(ONGLET_PLANTEURS) and pl_planteur and source
                        and remplacees.get((ONGLET_PLANTATIONS, canon(source)), {}).get("modifiees")):
                    # ex. Total area = somme des aires de Per farm, après leur remplacement (règle validée)
                    code = _colonne(tab, "Farmer Code", "Code Producteur", "Code planteur")
                    col = completer_planteurs(c, tab, code, pl, pl_planteur, pl_code, refs)
                    _reporter(cour, existante, col.valeurs)
                    modifiees = {l: v for l, v in col.valeurs.items() if not _egal(tab.at[l, existante], v)}
                    lettre = get_column_letter(list(tab.columns).index(existante) + 1)
                    remplissages.setdefault(exacts[t], {}).update({f"{lettre}{l}": v for l, v in modifiees.items()})
                    rapport.append({
                        "Onglet": exacts[t], "Colonne de la référence": c, "Statut": RECALCULEE,
                        "Règle": col.regle + f" ; recalculée car « {source} » de Per farm a été remplacée",
                        "Cellules remplies": len(col.valeurs), "Valeurs modifiées": len(modifiees),
                        "Lignes sans valeur": len(tab) - len(col.valeurs),
                        "dont Per farm": len(col.valeurs)})
                    continue
                if existante is None or not colonne_vide(tab[existante]):
                    rapport.append({"Onglet": exacts[t], "Colonne de la référence": c,
                                    "Statut": "Déjà présente : inchangée"})
                    continue
            if norm(t) == norm(ONGLET_PLANTEURS) and pl_planteur:
                code = _colonne(tab, "Farmer Code", "Code Producteur", "Code planteur")
                col = completer_planteurs(c, tab, code, pl, pl_planteur, pl_code, refs)
            elif norm(t) == norm(ONGLET_PLANTATIONS) and pl_planteur and pl_code:
                col = completer_plantations(c, tab, pl_code, pl_planteur, refs)
            else:
                col = None
            if col is not None:
                col = _estimation(t, c, cour, col)
            valeurs = col.valeurs if col else {}
            sources = pd.Series(list(col.sources.values()) if col else [], dtype=object)
            if existante is None:
                ajouts.setdefault(exacts[t], []).append(NouvelleColonne(c, valeurs))
            else:  # colonne présente mais vide : remplie en place (en-tête et style d'origine gardés)
                lettre = get_column_letter(list(tab.columns).index(existante) + 1)
                remplissages.setdefault(exacts[t], {}).update({f"{lettre}{l}": v for l, v in valeurs.items()})
            if valeurs:
                _reporter(cour, existante or c, valeurs)
            rapport.append({
                "Onglet": exacts[t], "Colonne de la référence": c, "Statut": AJOUTEE if existante is None else REMPLIE,
                "Règle": col.regle if col else "Pas de règle : colonne laissée vide",
                "Cellules remplies": len(valeurs), "Lignes sans valeur": len(tab) - len(valeurs),
                "dont FT": int((sources == SRC_FT).sum()) if len(sources) else 0,
                "dont RA": int((sources == SRC_RA).sum()) if len(sources) else 0,
                "dont FT et RA": int((sources == "FT et RA").sum()) if len(sources) else 0,
                "dont Per farm": int((sources == SRC_OCEAN).sum()) if len(sources) else 0,
                "dont superficie × rendement": int((sources == SRC_CALCUL).sum()) if len(sources) else 0})
    cols = ["Onglet", "Colonne de la référence", "Statut", "Règle", "Cellules remplies", "Valeurs modifiées",
            "Lignes sans valeur",
            "dont FT", "dont RA", "dont FT et RA", "dont Per farm", "dont superficie × rendement"]
    if remplissages:
        data = remplacer_cellules(data, remplissages)
    return ResultatCompletion(ajouter_colonnes(data, ajouts), pd.DataFrame(rapport).reindex(columns=cols))
