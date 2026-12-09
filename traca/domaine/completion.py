"""Complétion d'un registre OCEAN selon la référence (REFERENCE_REGISTRE_OCEAN) : pour chaque colonne
de la référence, si le registre l'a déjà, on n'y touche pas ; sinon on l'ajoute et on la remplit.

Règles de remplissage (validées) :
- Per farmer (planteur) : tout se déduit de ses plantations dans « Per farm » :
    Rendement moyen = somme des rendements ; Estimation = somme des estimations (règles validées) ;
    surface et nombre de plantations ; genre, section, entrepôt, coopérative, pays, type = valeur dominante
    par surface ; Certification = « RA » si toutes ses plantations sont « RA » dans « Per farm » (planteurs RA
    seulement), sinon « FT/RA » si le code est dans les deux référentiels, sinon « FT » ou « RA ».
    Si « Per farm » n'a pas de valeur, Rendement / Estimation viennent du FT, puis du RA.
- Per farm (plantation, seulement si la colonne manque) :
    Aire (Ha)       : « SUPERFICIE » du FT, sinon RA « 4. Superficie des produits agricoles certifiés »
    Rendement moyen : « rendement moyen » du FT, sinon RA « 5. Estimation totale » ÷ « 4. Superficie »
    Estimation      : « Estimaion » du FT, sinon RA « 5. Estimation totale »
    Longitude / Latitude : LONDITUDE / LATITUDE du FT, sinon RA (les deux de la même source)
    Certification   : « FT/RA » si la plantation est dans les deux référentiels, sinon « FT » ou « RA »
Une colonne sans règle reste vide."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

import pandas as pd

from traca.domaine.conformite import cle_exacte
from traca.domaine.regroupement import RULE_DOMINANT, pick, to_float

SRC_FT, SRC_RA, SRC_OCEAN = "FT", "RA", "Per farm (OCEAN)"


def norm(texte) -> str:
    """En-tête normalisé : minuscules, sans accents, espaces simples."""
    t = unicodedata.normalize("NFKD", str(texte or "").replace("’", "'")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).strip().casefold()


def colonnes_manquantes(reference: list[str], registre: list[str]) -> list[str]:
    """Colonnes de la référence absentes du registre (dans l'ordre de la référence)."""
    presentes = {norm(c) for c in registre if c is not None}
    return [c for c in reference if c is not None and norm(c) not in presentes]


def _vide(v) -> bool:
    return v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == ""


def _nombre(v) -> float | None:
    return None if _vide(v) else to_float(v)


@dataclass
class Referentiels:
    """Données utiles des référentiels, indexées par clé exacte (cle_exacte) du code."""
    ft_planteurs: set[str] = field(default_factory=set)
    ra_planteurs: set[str] = field(default_factory=set)
    # code plantation → {"superficie", "rendement", "estimation", "latitude", "longitude"}
    ft_plantations: dict[str, dict] = field(default_factory=dict)
    # code plantation → {"latitude", "longitude"}
    ra_unites: dict[str, dict] = field(default_factory=dict)
    # code planteur → {"superficie", "estimation"} (RA, onglet 2)
    ra_produits: dict[str, dict] = field(default_factory=dict)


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
    n = norm(colonne)
    out = Colonne()
    for ligne, row in plantations.iterrows():
        kp, kf = cle_exacte(row[col_plantation]), cle_exacte(row[col_planteur])
        ft, ra = refs.ft_plantations.get(kp), refs.ra_unites.get(kp)
        if n.startswith("rendement moyen"):
            out.regle = "FT « rendement moyen », sinon RA estimation ÷ superficie"
            v = _nombre(ft.get("rendement")) if ft else None
            out.poser(ligne, *((v, SRC_FT) if v is not None else (_rendement_ra(refs.ra_produits.get(kf)), SRC_RA)))
        elif n.startswith("estimation moyenne"):
            out.regle = "FT « Estimaion », sinon RA « 5. Estimation totale »"
            v = _nombre(ft.get("estimation")) if ft else None
            if v is None and refs.ra_produits.get(kf):
                out.poser(ligne, _nombre(refs.ra_produits[kf].get("estimation")), SRC_RA)
            else:
                out.poser(ligne, v, SRC_FT)
        elif n == "aire (ha)":
            out.regle = "FT « SUPERFICIE », sinon RA « 4. Superficie des produits agricoles certifiés »"
            v = _nombre(ft.get("superficie")) if ft else None
            if v is None and refs.ra_produits.get(kf):
                out.poser(ligne, _nombre(refs.ra_produits[kf].get("superficie")), SRC_RA)
            else:
                out.poser(ligne, v, SRC_FT)
        elif n in ("longitude", "latitude"):
            out.regle = "FT LONDITUDE/LATITUDE, sinon RA « 5. Longitude » / « 4. Latitude » (même source)"
            for src, d in ((SRC_FT, ft), (SRC_RA, ra)):
                if d and _nombre(d.get("latitude")) is not None and _nombre(d.get("longitude")) is not None:
                    out.poser(ligne, _nombre(d.get(n)), src)
                    break
        elif n == "certification":
            out.regle = "FT/RA si la plantation est dans les deux référentiels, sinon FT ou RA"
            out.poser(ligne, *_certification(kp in refs.ft_plantations, kp in refs.ra_unites))
        else:
            out.regle = "Pas de règle : colonne laissée vide"
    return out


# -------------------------------------------------------------------------------------- Per farmer
_DOMINANTES = {"genre": "Genre", "section": "Section", "nom entrepot": "Nom entrepôt",
               "cooperative/group name": "Cooperative/Group Name", "pays": "Pays", "type": "Type"}


def completer_planteurs(colonne: str, planteurs: pd.DataFrame, col_code: str, plantations: pd.DataFrame,
                        col_planteur: str, col_plantation: str, refs: Referentiels) -> Colonne:
    """Valeurs d'une colonne ajoutée à « Per farmer » (index = ligne Excel). plantations : « Per farm »."""
    n = norm(colonne)
    out = Colonne()
    cols_pf = {norm(c): c for c in plantations.columns}
    groupes = {k: g for k, g in plantations.groupby(plantations[col_planteur].map(cle_exacte))}
    for ligne, code in planteurs[col_code].items():
        k = cle_exacte(code)
        g = groupes.get(k)
        if n.startswith("total area"):
            out.regle = "Somme des « Aire (Ha) » de ses plantations (Per farm)"
            if g is not None and "aire (ha)" in cols_pf:
                out.poser(ligne, round(sum(to_float(v) for v in g[cols_pf["aire (ha)"]]), 4), SRC_OCEAN)
        elif n == "#plantations":
            out.regle = "Nombre de ses plantations (Per farm)"
            if g is not None:
                out.poser(ligne, len(g), SRC_OCEAN)
        elif n in _DOMINANTES:
            out.regle = "Valeur dominante (plus grande surface) de ses plantations (Per farm)"
            c = cols_pf.get(norm(_DOMINANTES[n]))
            if g is not None and c is not None:
                aires = g[cols_pf["aire (ha)"]] if "aire (ha)" in cols_pf else [1] * len(g)
                out.poser(ligne, pick(list(zip(g[c], map(to_float, aires))), RULE_DOMINANT), SRC_OCEAN)
        elif n.startswith("rendement moyen") or n.startswith("estimation moyenne"):
            # 1. Per farm (valeurs du registre) ; 2. FT ; 3. RA — secours seulement si Per farm est vide.
            ft = [refs.ft_plantations[kp] for kp in (g[col_plantation].map(cle_exacte) if g is not None else [])
                  if kp in refs.ft_plantations]
            if n.startswith("rendement"):
                out.regle = ("Somme des « Rendement moyen (kg/ha) » de ses plantations (Per farm) ; à défaut FT "
                             "« rendement moyen » (somme), puis RA estimation ÷ superficie")
                c = cols_pf.get("rendement moyen (kg/ha)")
                rends = [v for v in map(_nombre, g[c]) if v is not None] if g is not None and c else []
                rends_ft = [v for v in (_nombre(p.get("rendement")) for p in ft) if v is not None]
                if rends:
                    out.poser(ligne, round(sum(rends), 4), SRC_OCEAN)
                elif rends_ft:
                    out.poser(ligne, round(sum(rends_ft), 4), SRC_FT)
                else:
                    out.poser(ligne, _rendement_ra(refs.ra_produits.get(k)), SRC_RA)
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
                elif refs.ra_produits.get(k):
                    out.poser(ligne, _nombre(refs.ra_produits[k].get("estimation")), SRC_RA)
        elif n == "certification":
            out.regle = ("« RA » si toutes ses plantations sont « RA » dans Per farm ; sinon FT/RA si le planteur "
                         "est dans les deux référentiels, FT ou RA")
            c = cols_pf.get("certification")
            certs = ({str(v).strip().upper() for v in g[c] if not _vide(v)} if g is not None and c else set())
            if certs == {"RA"}:  # planteur RA seulement dans le registre : gardé « RA » (décision validée)
                out.poser(ligne, "RA", SRC_OCEAN)
            else:
                out.poser(ligne, *_certification(k in refs.ft_planteurs, k in refs.ra_planteurs))
        else:
            out.regle = "Pas de règle : colonne laissée vide"
    return out
