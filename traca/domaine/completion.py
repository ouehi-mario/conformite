"""Complétion d'un registre OCEAN selon la référence (REFERENCE_REGISTRE_OCEAN) : pour chaque colonne
de la référence, si le registre l'a déjà, on n'y touche pas ; sinon on l'ajoute et on la remplit.

Règles de remplissage (validées) :
- Per farmer (planteur) : tout se déduit de ses plantations dans « Per farm » :
    Rendement moyen = somme des estimations ÷ somme des aires (moyenne pondérée par la surface) ;
    Estimation = somme des estimations (règles validées) ;
    surface et nombre de plantations ; genre, section, entrepôt, coopérative, pays, type = valeur dominante
    par surface ; Certification = « RA » si toutes ses plantations sont « RA » dans « Per farm » (planteurs RA
    seulement), sinon « FT/RA » si le code est dans les deux référentiels, sinon « FT » ou « RA ».
    Si « Per farm » n'a pas de valeur, Rendement / Estimation viennent du FT, puis du RA.
- Per farm (plantation, si la colonne manque ou est vide, ou en remplacement) :
    Aire (Ha)       : « SUPERFICIE » du FT, sinon RA « 4. Superficie des produits agricoles certifiés »
    Rendement moyen : « rendement moyen » du FT, sinon RA « 5. Estimation totale » ÷ « 4. Superficie »
    Estimation      : « Estimaion » du FT, sinon RA « 5. Estimation totale »
    Le RA ne donne superficie et estimation que par planteur (onglet 2). Pour un planteur qui a plusieurs
    plantations dans « Per farm » (règle validée) : Aire = « 3. Superficie de l'unité agricole » (RA, onglet 3) ;
    Estimation = estimation du planteur répartie au prorata des superficies de ses unités RA ;
    Rendement = cette estimation ÷ cette superficie.
    Longitude / Latitude : LONDITUDE / LATITUDE du FT, sinon RA (les deux de la même source)
    Certification   : « FT/RA » si la plantation est dans les deux référentiels, sinon « FT » ou « RA »
Estimation écrite (Per farm et Per farmer, règle validée le 22/12/2026) : superficie × rendement moyen de la
ligne, avec les valeurs du fichier complété (Aire (Ha) × Rendement ; Total area × Rendement) ; les règles
ci-dessus ne servent que pour une ligne sans superficie ou sans rendement.
Une colonne sans règle reste vide. Une colonne présente mais entièrement vide est remplie comme une
colonne manquante (règle validée) ; une colonne qui a déjà des valeurs n'est jamais touchée."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from traca.domaine.conformite import cle_exacte, cle_format
from traca.domaine.entetes import canon
from traca.domaine.regroupement import RULE_DOMINANT, pick, to_float

SRC_FT, SRC_RA, SRC_OCEAN = "FT", "RA", "Per farm (OCEAN)"
SRC_CALCUL = "Superficie × rendement"


def colonnes_manquantes(reference: list[str], registre: list[str]) -> list[str]:
    """Colonnes de la référence absentes du registre (dans l'ordre de la référence). Une colonne écrite
    dans l'autre langue (« Farm Code » pour « Code Plantation »…) compte comme présente."""
    presentes = {canon(c) for c in registre if c is not None}
    return [c for c in reference if c is not None and canon(c) not in presentes]


def _vide(v) -> bool:
    return v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == ""


def colonne_vide(valeurs) -> bool:
    """True si aucune cellule de la colonne n'a de valeur."""
    return all(_vide(v) for v in valeurs)


def _nombre(v) -> float | None:
    return None if _vide(v) else to_float(v)


@dataclass
class Referentiels:
    """Données utiles des référentiels, indexées par clé exacte (cle_exacte) du code.

    Pour retrouver un code du registre, utiliser `cle` : clé exacte, sinon le code du référentiel écrit
    à un format près (« SOL-DJI-0002 P1 » pour « SOL-DJI-0002-P1 »), s'il est le seul dans ce cas."""
    ft_planteurs: set[str] = field(default_factory=set)
    ra_planteurs: set[str] = field(default_factory=set)
    # code plantation → {"superficie", "rendement", "estimation", "latitude", "longitude"}
    ft_plantations: dict[str, dict] = field(default_factory=dict)
    # code plantation → {"latitude", "longitude", "superficie", "planteur"} (RA, onglet 3)
    ra_unites: dict[str, dict] = field(default_factory=dict)
    # code planteur → {"superficie", "estimation"} (RA, onglet 2)
    ra_produits: dict[str, dict] = field(default_factory=dict)
    _formats: dict[str, dict[str, str | None]] = field(default_factory=dict, repr=False, compare=False)

    def cle(self, collection: str, code) -> str:
        """Clé de `code` dans la collection (ex. « ra_unites ») : exacte, sinon à un format près (unique)."""
        d = getattr(self, collection)
        k = cle_exacte(code)
        if not k or k in d:
            return k
        if collection not in self._formats:
            index: dict[str, str | None] = {}
            for x in d:
                f = cle_format(x)
                index[f] = None if f in index else x  # deux codes au même format : ambigu, pas de secours
            self._formats[collection] = index
        return self._formats[collection].get(cle_format(k)) or k

    def superficie_unites(self, planteur: str) -> float:
        """Somme des superficies des unités RA du planteur (clé du RA)."""
        if "_sup_unites" not in self._formats:
            tot: dict[str, float] = {}
            for u in self.ra_unites.values():
                sup = _nombre(u.get("superficie"))
                if u.get("planteur") and sup:
                    tot[u["planteur"]] = tot.get(u["planteur"], 0.0) + sup
            self._formats["_sup_unites"] = tot
        return self._formats["_sup_unites"].get(planteur, 0.0)

    def valeurs_ra(self, planteur, plantation, plusieurs: bool) -> dict | None:
        """{superficie, estimation, rendement} RA d'une plantation (None si le RA n'a rien).
        plusieurs : le planteur a plusieurs plantations dans « Per farm » → unité RA et prorata."""
        kf = self.cle("ra_produits", planteur)
        prod = self.ra_produits.get(kf)
        if not plusieurs:
            if not prod:
                return None
            return {"superficie": _nombre(prod.get("superficie")), "estimation": _nombre(prod.get("estimation")),
                    "rendement": _rendement_ra(prod)}
        unite = self.ra_unites.get(self.cle("ra_unites", plantation))
        sup = _nombre(unite.get("superficie")) if unite else None
        if not sup:
            return None
        total = self.superficie_unites(unite.get("planteur") or kf)
        est = _nombre(prod.get("estimation")) if prod else None
        part = round(est * sup / total, 2) if est is not None and total else None
        return {"superficie": sup, "estimation": part, "rendement": round(part / sup, 2) if part is not None else None}


def _certification(dans_ft: bool, dans_ra: bool) -> tuple[str | None, str | None]:
    if dans_ft and dans_ra:
        return "FT/RA", "FT et RA"
    if dans_ft:
        return "FT", SRC_FT
    if dans_ra:
        return "RA", SRC_RA
    return None, None


def _rendement_ra(produit: dict | None) -> float | None:
    if not produit:
        return None
    sup, est = _nombre(produit.get("superficie")), _nombre(produit.get("estimation"))
    return round(est / sup, 2) if sup and est is not None else None


def _rendement_pondere(plantations: list[dict]) -> float | None:
    """Rendement (kg/ha) d'un planteur : somme des estimations ÷ somme des superficies de ses plantations.
    Une plantation sans estimation mais avec un rendement compte pour rendement × superficie ; une plantation
    sans superficie (ou sans estimation ni rendement) est ignorée."""
    kg = ha = 0.0
    for p in plantations:
        sup = _nombre(p.get("superficie"))
        if not sup:
            continue
        est = _nombre(p.get("estimation"))
        if est is None:
            rend = _nombre(p.get("rendement"))
            if rend is None:
                continue
            est = rend * sup
        kg, ha = kg + est, ha + sup
    return round(kg / ha, 2) if ha else None


@dataclass
class Colonne:
    """Valeurs calculées pour une colonne ajoutée : {ligne Excel: valeur} et source de chaque valeur."""
    valeurs: dict[int, object] = field(default_factory=dict)
    sources: dict[int, str] = field(default_factory=dict)
    regle: str = ""

    def poser(self, ligne: int, valeur, source: str | None) -> None:
        if not _vide(valeur):
            self.valeurs[ligne] = valeur
            self.sources[ligne] = source or ""


# --------------------------------------------------------------------------------------- Per farm
def completer_plantations(colonne: str, plantations: pd.DataFrame, col_plantation: str, col_planteur: str,
                          refs: Referentiels) -> Colonne:
    """Valeurs d'une colonne ajoutée à « Per farm » (index = ligne Excel)."""
    n = canon(colonne)
    out = Colonne()
    nb = plantations[col_planteur].map(cle_exacte).value_counts()
    multi = " ; planteur à plusieurs plantations : unité RA (onglet 3), estimation au prorata des superficies"
    regles = {"rendement": "FT « rendement moyen », sinon RA estimation ÷ superficie" + multi,
              "estimation": "FT « Estimaion », sinon RA « 5. Estimation totale »" + multi,
              "superficie": "FT « SUPERFICIE », sinon RA « 4. Superficie des produits agricoles certifiés »" + multi}
    champ = ("rendement" if n.startswith("rendement moyen") else "estimation" if n.startswith("estimation moyenne")
             else "superficie" if n == "aire (ha)" else None)
    for ligne, row in plantations.iterrows():
        kp_ft, kp_ra = refs.cle("ft_plantations", row[col_plantation]), refs.cle("ra_unites", row[col_plantation])
        ft, ra = refs.ft_plantations.get(kp_ft), refs.ra_unites.get(kp_ra)
        if champ:
            out.regle = regles[champ]
            v = _nombre(ft.get(champ)) if ft else None
            if v is not None:
                out.poser(ligne, v, SRC_FT)
            else:
                plusieurs = nb.get(cle_exacte(row[col_planteur]), 0) > 1
                r = refs.valeurs_ra(row[col_planteur], row[col_plantation], plusieurs)
                out.poser(ligne, r.get(champ) if r else None, SRC_RA)
        elif n in ("longitude", "latitude"):
            out.regle = "FT LONDITUDE/LATITUDE, sinon RA « 5. Longitude » / « 4. Latitude » (même source)"
            for src, d in ((SRC_FT, ft), (SRC_RA, ra)):
                if d and _nombre(d.get("latitude")) is not None and _nombre(d.get("longitude")) is not None:
                    out.poser(ligne, _nombre(d.get(n)), src)
                    break
        elif n == "certification":
            out.regle = "FT/RA si la plantation est dans les deux référentiels, sinon FT ou RA"
            out.poser(ligne, *_certification(kp_ft in refs.ft_plantations, kp_ra in refs.ra_unites))
        else:
            out.regle = "Pas de règle : colonne laissée vide"
    return out


def estimation_aire_rendement(tableau: pd.DataFrame, col_aire: str, col_rendement: str,
                              base: Colonne | None = None) -> Colonne:
    """Estimation (kg) = superficie × rendement moyen de la même ligne (règle validée le 22/12/2026), avec les
    valeurs écrites dans le fichier complété. Une ligne sans superficie ou sans rendement garde la valeur de
    `base` (FT, RA ou Per farm)."""
    out = Colonne(regle="Superficie × rendement moyen de la ligne" + (f" ; à défaut {base.regle}" if base else ""))
    for ligne, row in tableau.iterrows():
        aire, rend = _nombre(row[col_aire]), _nombre(row[col_rendement])
        if aire is not None and rend is not None:
            out.poser(ligne, round(aire * rend, 2), SRC_CALCUL)
        elif base is not None and ligne in base.valeurs:
            out.poser(ligne, base.valeurs[ligne], base.sources.get(ligne))
    return out


# -------------------------------------------------------------------------------------- Per farmer
_DOMINANTES = {"genre": "Genre", "section": "Section", "nom entrepot": "Nom entrepôt",
               "cooperative/group name": "Cooperative/Group Name", "pays": "Pays", "type": "Type"}


def completer_planteurs(colonne: str, planteurs: pd.DataFrame, col_code: str, plantations: pd.DataFrame,
                        col_planteur: str, col_plantation: str, refs: Referentiels) -> Colonne:
    """Valeurs d'une colonne ajoutée à « Per farmer » (index = ligne Excel). plantations : « Per farm »."""
    n = canon(colonne)
    out = Colonne()
    cols_pf = {canon(c): c for c in plantations.columns}
    groupes = {k: g for k, g in plantations.groupby(plantations[col_planteur].map(cle_exacte))}
    for ligne, code in planteurs[col_code].items():
        k = cle_exacte(code)
        g = groupes.get(k)
        kr = refs.cle("ra_produits", code)
        if n.startswith("total area"):
            out.regle = "Somme des « Aire (Ha) » de ses plantations (Per farm)"
            if g is not None and "aire (ha)" in cols_pf:
                out.poser(ligne, round(sum(_nombre(v) or 0.0 for v in g[cols_pf["aire (ha)"]]), 4), SRC_OCEAN)
        elif n == "#plantations":
            out.regle = "Nombre de ses plantations (Per farm)"
            if g is not None:
                out.poser(ligne, len(g), SRC_OCEAN)
        elif n in _DOMINANTES:
            out.regle = "Valeur dominante (plus grande surface) de ses plantations (Per farm)"
            c = cols_pf.get(canon(_DOMINANTES[n]))
            if g is not None and c is not None:
                aires = g[cols_pf["aire (ha)"]] if "aire (ha)" in cols_pf else [1] * len(g)
                out.poser(ligne, pick(list(zip(g[c], map(to_float, aires))), RULE_DOMINANT), SRC_OCEAN)
        elif n.startswith("rendement moyen") or n.startswith("estimation moyenne"):
            # 1. Per farm (valeurs du registre) ; 2. FT ; 3. RA — secours seulement si Per farm est vide.
            cles_ft = [refs.cle("ft_plantations", c) for c in g[col_plantation]] if g is not None else []
            ft = [refs.ft_plantations[kp] for kp in cles_ft if kp in refs.ft_plantations]
            if n.startswith("rendement"):
                out.regle = ("Moyenne pondérée par la surface : somme des estimations de ses plantations ÷ somme "
                             "de leurs aires (Per farm) ; à défaut même calcul sur le FT, puis RA estimation ÷ "
                             "superficie")
                lignes_pf = []
                if g is not None:
                    ce, ca, cr = (cols_pf.get(x) for x in ("estimation moyenne (kg)", "aire (ha)",
                                                           "rendement moyen (kg/ha)"))
                    lignes_pf = [{"estimation": r.get(ce) if ce else None, "superficie": r.get(ca) if ca else None,
                                  "rendement": r.get(cr) if cr else None} for _, r in g.iterrows()]
                v = _rendement_pondere(lignes_pf)
                if v is not None:
                    out.poser(ligne, v, SRC_OCEAN)
                elif (v := _rendement_pondere(ft)) is not None:
                    out.poser(ligne, v, SRC_FT)
                else:
                    out.poser(ligne, _rendement_ra(refs.ra_produits.get(kr)), SRC_RA)
            else:
                out.regle = ("Somme des « Estimation moyenne (kg) » de ses plantations (Per farm) ; à défaut FT "
                             "« Estimaion », puis RA « 5. Estimation totale »")
                c = cols_pf.get("estimation moyenne (kg)")
                ests = [e for e in map(_nombre, g[c]) if e is not None] if g is not None and c else []
                ests_ft = [e for e in (_nombre(p.get("estimation")) for p in ft) if e is not None]
                if ests:
                    out.poser(ligne, round(sum(ests), 4), SRC_OCEAN)
                elif ests_ft:
                    out.poser(ligne, round(sum(ests_ft), 4), SRC_FT)
                elif refs.ra_produits.get(kr):
                    out.poser(ligne, _nombre(refs.ra_produits[kr].get("estimation")), SRC_RA)
        elif n == "certification":
            out.regle = ("« RA » si toutes ses plantations sont « RA » dans Per farm ; sinon FT/RA si le planteur "
                         "est dans les deux référentiels, FT ou RA")
            c = cols_pf.get("certification")
            certs = ({str(v).strip().upper() for v in g[c] if not _vide(v)} if g is not None and c else set())
            if certs == {"RA"}:  # planteur RA seulement dans le registre : gardé « RA » (décision validée)
                out.poser(ligne, "RA", SRC_OCEAN)
            else:
                out.poser(ligne, *_certification(refs.cle("ft_planteurs", code) in refs.ft_planteurs,
                                                 refs.cle("ra_planteurs", code) in refs.ra_planteurs))
        else:
            out.regle = "Pas de règle : colonne laissée vide"
    return out
