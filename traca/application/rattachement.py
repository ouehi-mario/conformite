"""Rattacher les parcelles mal rattachées du registre OCEAN, avec le RA comme preuve (superficie et GPS des
unités agricoles). Règle : traca.domaine.rattachement. Les fichiers chargés ne sont jamais modifiés.

Dans la copie produite :
- « Per farm » : Farmer Code de chaque parcelle rattachée = code du planteur tel qu'écrit dans « Per farmer » ;
  genre et section = ceux de ce planteur dans « Per farmer » ;
- « Per farmer » : pour chaque planteur qui gagne ou perd une parcelle, surface totale, nombre de plantations,
  estimation et rendement recalculés à partir de ses parcelles (0 s'il n'en a plus) ;
- parcelles « remplacées par le RA » : superficie, latitude et longitude de « Per farm » = celles de l'unité RA
  du planteur du code ; estimation = rendement moyen × nouvelle superficie ; le polygone (wkt_geom) n'est pas
  touché ;
- chaque cellule dont la valeur change est surlignée en orange et listée dans un onglet « Modifications »
  (onglet, cellule, code, colonne, ancienne et nouvelle valeur, motif)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from openpyxl.utils import get_column_letter

from traca.application.conformite import OC_PLANTATIONS, OC_PLANTATIONS_PARENT, OC_PLANTEURS, RA_UNITE
from traca.domaine import rattachement as regle
from traca.domaine.conformite import cle_format
from traca.domaine.entetes import synonymes
from traca.infrastructure.excel.conformite import lire_onglets, trouver_colonne
from traca.infrastructure.excel.marquage import ajouter_onglet, surligner
from traca.infrastructure.excel.remplacement_cellules import remplacer_cellules

RATTACHER, A_VERIFIER = regle.RATTACHER, regle.A_VERIFIER


def _colonne(colonnes, *noms: str) -> str | None:
    """Colonne trouvée (synonymes français / anglais compris), sinon None."""
    tous = [s for n in noms for s in synonymes(n)]
    try:
        return trouver_colonne(colonnes, *tous)
    except ValueError:
        return None


@dataclass
class Analyse:
    parcelles: pd.DataFrame          # parcelles mal rattachées : décision, motif, preuves
    planteurs: pd.DataFrame          # « Per farmer » (index = ligne Excel)
    plantations: pd.DataFrame        # « Per farm » (index = ligne Excel)
    onglet_planteurs: str
    onglet_parcelles: str
    col: dict                        # rôle → nom exact de colonne (None si absente)
    nb_parcelles: int


def analyser(ocean: bytes | str | Path, ra: bytes | str | Path) -> Analyse:
    f = lire_onglets(ocean, {OC_PLANTEURS.onglet: OC_PLANTEURS.ligne_entete,
                             OC_PLANTATIONS.onglet: OC_PLANTATIONS.ligne_entete})
    pf, pa = f[OC_PLANTEURS.onglet], f[OC_PLANTATIONS.onglet]
    u = lire_onglets(ra, {RA_UNITE: 2})[RA_UNITE].tableau
    tp, tu = pf.tableau, pa.tableau
    col = {
        "code": trouver_colonne(tp.columns, *synonymes(OC_PLANTEURS.colonne)),
        "surface_totale": _colonne(tp.columns, "Total Area", "Aire totale", "Superficie totale"),
        "nombre": _colonne(tp.columns, "#farms"),
        "estimation_totale": _colonne(tp.columns, "Estimation (kg)", "Estimation"),
        "rendement_planteur": _colonne(tp.columns, "Average Yield (kg/ha)"),
        "genre_planteur": _colonne(tp.columns, "Gender"),
        "section_planteur": _colonne(tp.columns, "Section"),
        "parent": trouver_colonne(tu.columns, *synonymes(OC_PLANTATIONS_PARENT.colonne)),
        "plantation": trouver_colonne(tu.columns, *synonymes(OC_PLANTATIONS.colonne)),
        "superficie": _colonne(tu.columns, "Area (Ha)"),
        "estimation": _colonne(tu.columns, "Average Estimation (kg)"),
        "latitude": _colonne(tu.columns, "Latitude"),
        "longitude": _colonne(tu.columns, "Longitude"),
        "rendement": _colonne(tu.columns, "Average Yield (kg/ha)"),
        "genre": _colonne(tu.columns, "Gender"),
        "section": _colonne(tu.columns, "Section"),
    }
    if col["surface_totale"] and col["estimation_totale"] == col["surface_totale"]:
        col["estimation_totale"] = None
    ra = regle.unites_ra(u[trouver_colonne(u.columns, "1. Identifiant interne unique")],
                         u[trouver_colonne(u.columns, "3. Superficie")],
                         u[trouver_colonne(u.columns, "4. Latitude")],
                         u[trouver_colonne(u.columns, "5. Longitude")],
                         u[trouver_colonne(u.columns, "2. Identifiant d")])
    parcelles = regle.classer(tu, col["parent"], col["plantation"], col["superficie"], col["latitude"],
                              col["longitude"], tp[col["code"]], ra)
    return Analyse(parcelles, tp, tu, pf.titre, pa.titre, col, len(tu))


def rattacher(ocean: bytes | str | Path, analyse: Analyse, lignes: set[int],
              remplacer: set[int] = frozenset()) -> tuple[bytes, pd.DataFrame]:
    """Copie du registre avec les parcelles `lignes` (lignes Excel de « Per farm ») rattachées au planteur de
    leur code, les valeurs des parcelles `remplacer` reprises du RA, et les totaux de « Per farmer »
    recalculés. Renvoie (fichier, totaux avant / après)."""
    a, col = analyse, analyse.col
    a_remplacer = a.parcelles[a.parcelles["Ligne OCEAN"].isin(remplacer)]
    hors = set(remplacer) - set(a_remplacer.loc[a_remplacer["_remplacable"], "Ligne OCEAN"])
    if hors:
        raise ValueError("Parcelle(s) sans valeur du RA à reprendre (lignes " + ", ".join(map(str, sorted(hors)))
                         + ").")
    choix = a.parcelles[a.parcelles["Ligne OCEAN"].isin(lignes)]
    refusees = set(lignes) - set(choix.loc[choix["_rattachable"], "Ligne OCEAN"])
    if refusees:
        raise ValueError("Parcelle(s) non rattachable(s) : le planteur du code n'est pas une seule fois dans "
                         "« Per farmer » (lignes " + ", ".join(map(str, sorted(refusees))) + ").")
    tp, tu = a.planteurs, a.plantations.copy()
    lettre_pa = {c: get_column_letter(list(tu.columns).index(c) + 1) for c in tu.columns}
    lettre_pf = {c: get_column_letter(list(tp.columns).index(c) + 1) for c in tp.columns}
    ligne_pf = {cle_format(v): l for l, v in tp[col["code"]].items() if isinstance(v, str) and v.strip()}

    cellules_pa: dict[str, object] = {}
    touches = set()
    for _, r in a_remplacer.iterrows():
        l = int(r["Ligne OCEAN"])
        touches.add(cle_format(tu.at[l, col["parent"]]))
        for c, v in (("superficie", r["RA · superficie"]), ("latitude", r["RA · latitude"]),
                     ("longitude", r["RA · longitude"])):
            if col[c] and v is not None and not pd.isna(v):
                tu.at[l, col[c]] = v
                cellules_pa[f"{lettre_pa[col[c]]}{l}"] = float(v)
        rend = regle.nombre(tu.at[l, col["rendement"]]) if col["rendement"] else None
        sup = regle.nombre(tu.at[l, col["superficie"]]) if col["superficie"] else None
        if col["estimation"] and rend is not None and sup is not None:
            tu.at[l, col["estimation"]] = rend * sup
            cellules_pa[f"{lettre_pa[col['estimation']]}{l}"] = rend * sup
    for _, r in choix.iterrows():
        l, nouveau = int(r["Ligne OCEAN"]), r["Planteur proposé"]
        touches |= {cle_format(tu.at[l, col["parent"]]), cle_format(nouveau)}
        tu.at[l, col["parent"]] = nouveau
        cellules_pa[f"{lettre_pa[col['parent']]}{l}"] = nouveau
        lp = ligne_pf[cle_format(nouveau)]
        for c_pa, c_pf in (("genre", "genre_planteur"), ("section", "section_planteur")):
            if col[c_pa] and col[c_pf]:
                v = tp.at[lp, col[c_pf]]
                if not pd.isna(v):
                    tu.at[l, col[c_pa]] = v
                    cellules_pa[f"{lettre_pa[col[c_pa]]}{l}"] = v

    groupes = {k: g for k, g in tu.groupby(tu[col["parent"]].map(cle_format))}
    cellules_pf: dict[str, object] = {}
    recap = []
    cibles = (("surface_totale", "surface"), ("nombre", "nombre"), ("estimation_totale", "estimation"),
              ("rendement_planteur", "rendement"))
    for k in sorted(touches):
        lp = ligne_pf.get(k)
        if lp is None:
            continue
        g = groupes.get(k, tu.iloc[0:0])
        t = regle.totaux_planteur(g, col["superficie"], col["estimation"])
        ligne = {"Ligne OCEAN": lp, "Planteur": tp.at[lp, col["code"]], "Parcelles après": t["nombre"]}
        for c, cle in cibles:
            if col[c]:
                cellules_pf[f"{lettre_pf[col[c]]}{lp}"] = t[cle]
                ligne[f"{col[c].strip()} avant"] = tp.at[lp, col[c]]
                ligne[f"{col[c].strip()} après"] = t[cle]
        recap.append(ligne)
    rattachees = {int(x) for x in choix["Ligne OCEAN"]}
    colonnes_rattachement = {col[c] for c in ("parent", "genre", "section") if col[c]}
    modifs, changees = [], {}
    for onglet, origine, cellules, code in ((a.onglet_parcelles, a.plantations, cellules_pa, col["plantation"]),
                                            (a.onglet_planteurs, tp, cellules_pf, col["code"])):
        par_lettre = {get_column_letter(i + 1): c for i, c in enumerate(origine.columns)}
        garde = {}
        for ref, nouvelle in cellules.items():
            lettre, ligne = ref.rstrip("0123456789"), int(ref[len(ref.rstrip("0123456789")):])
            nom_col = par_lettre[lettre]
            ancienne = origine.at[ligne, nom_col]
            if _identiques(ancienne, nouvelle):
                continue
            garde[ref] = nouvelle
            motif = ("Total recalculé" if onglet == a.onglet_planteurs else
                     "Rattachement" if ligne in rattachees and nom_col in colonnes_rattachement else "Reprise du RA")
            modifs.append([onglet, ref, ligne, origine.at[ligne, code], str(nom_col).strip(),
                           None if pd.isna(ancienne) else ancienne, nouvelle, motif])
        changees[onglet] = garde
    data = ocean if isinstance(ocean, bytes) else Path(ocean).read_bytes()
    fichier = remplacer_cellules(data, changees)
    fichier = surligner(fichier, {o: set(c) for o, c in changees.items()})
    if modifs:
        fichier = ajouter_onglet(fichier, "Modifications",
                                 [["Onglet", "Cellule", "Ligne", "Code", "Colonne", "Ancienne valeur",
                                   "Nouvelle valeur", "Motif"]] + modifs,
                                 largeurs=[14, 9, 8, 16, 24, 18, 18, 18])
    return fichier, pd.DataFrame(recap)


def _identiques(ancienne, nouvelle) -> bool:
    a, n = regle.nombre(ancienne), regle.nombre(nouvelle)
    if a is not None and n is not None and not isinstance(ancienne, str):
        return abs(a - n) <= 1e-9 * max(1.0, abs(a))
    return (None if pd.isna(ancienne) else ancienne) == nouvelle
