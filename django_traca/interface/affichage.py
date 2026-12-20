"""Mise en forme pour les gabarits : nombres à la française, statuts colorés, indicateurs, tableaux paginés,
réponses de téléchargement.

Les couleurs et les seuils sont ceux de l'application Streamlit (traca/presentation/streamlit/habillage.py et
ui.py) ; tests/test_django.py vérifie qu'ils restent identiques."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlencode

import pandas as pd
from django.http import HttpResponse
from django.utils.http import content_disposition_header

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PDF = "application/pdf"
ESPACE = "\u00a0"


# ------------------------------------------------------------------ nombres
def fmt(n, dec=0) -> str:
    """« 3 842 », « 71,4 » (espace insécable pour les milliers, virgule décimale)."""
    if n is None or (not isinstance(n, str) and pd.isna(n)):
        return "-"
    return f"{n:,.{dec}f}".replace(",", ESPACE).replace(".", ",")


def pct(x, dec=1) -> str:
    if x is None or pd.isna(x):
        return "-"
    return f"{fmt(x * 100, dec)}{ESPACE}%"


JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


def date_du_jour(d: date) -> str:
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]} {d.year}"


def campagne(d: date) -> str:
    """Campagne cacao en cours (elle commence en octobre) ; TRACA_CAMPAGNE la remplace."""
    if os.environ.get("TRACA_CAMPAGNE"):
        return os.environ["TRACA_CAMPAGNE"]
    debut = d.year if d.month >= 10 else d.year - 1
    return f"{debut}-{debut + 1}"


# ------------------------------------------------------------------ statuts (mêmes valeurs que habillage.py)
@dataclass(frozen=True)
class Statut:
    couleur: str
    texte: str
    icone: str
    libelle: str
    nom: str


CONFORME = Statut("#2E7D32", "#1B5E20", "✓", "Conforme", "green")
A_VERIFIER = Statut("#E08A00", "#8A4B00", "⚠", "À vérifier", "orange")
ANOMALIE = Statut("#C62828", "#B71C1C", "✕", "Anomalie", "red")
INFORMATION = Statut("#1565C0", "#0D47A1", "ℹ", "Information", "blue")
NEUTRE = Statut("#8A8FA8", "#4B5563", "", "", "gray")
STATUTS = {s.nom: s for s in (CONFORME, A_VERIFIER, ANOMALIE, INFORMATION, NEUTRE)}
SEUIL_CONFORME, SEUIL_A_VERIFIER = 0.99, 0.95


def statut_taux(taux: float) -> Statut:
    if taux >= SEUIL_CONFORME:
        return CONFORME
    if taux >= SEUIL_A_VERIFIER:
        return A_VERIFIER
    return ANOMALIE


def etiquette(nom: str, texte: str) -> str:
    """Texte précédé de l'icône du statut : la couleur n'est jamais le seul repère."""
    icone = STATUTS[nom].icone
    return f"{icone} {texte}" if icone else texte


# ------------------------------------------------------------------ indicateurs
def metrique(libelle: str, valeur, delta: str | None = None, statut: str = "gray", aide: str = "", *,
             icone: str = "", accent: str = "") -> dict:
    """Indicateur : libellé, valeur, et une ligne de statut (texte avec icône, couleur du statut).
    icone : pictogramme de la pastille (par défaut celui du statut) ; accent : couleur du liseré (par défaut le statut)."""
    return {"libelle": libelle, "valeur": valeur if isinstance(valeur, str) else fmt(valeur),
            "delta": etiquette(statut, delta) if delta else "", "statut": statut, "aide": aide,
            "icone": icone, "accent": accent or statut}


def alerte(libelle: str, n: int, *, valeur: str | None = None, ok: str = "aucun", ko: str = "à vérifier",
           grave: bool = False, aide: str = "") -> dict:
    """✓ vert si n = 0, ⚠ orange (✕ rouge si grave) sinon (comme ui.indicateur_alerte)."""
    statut = ("red" if grave else "orange") if n else "green"
    return metrique(libelle, valeur if valeur is not None else fmt(n), ko if n else ok, statut, aide)


def message(genre: str, texte: str, titre: str = "") -> dict:
    """Encadré : genre = success, info, warning ou error. Le texte peut contenir **gras**."""
    return {"genre": genre, "texte": texte, "titre": titre}


# ------------------------------------------------------------------ tableaux
def _cellule(v, col: str, formats: dict) -> tuple[str, bool]:
    """(texte, numérique ?) d'une cellule."""
    f = formats.get(col)
    if v is None or (not isinstance(v, (str, list, tuple, dict)) and pd.isna(v)):
        return "", False
    if f == "pct":
        return pct(v), True
    if isinstance(f, int) and isinstance(v, (int, float)) and not isinstance(v, bool):
        return fmt(v, f), True
    if isinstance(v, pd.Timestamp) or hasattr(v, "strftime"):
        try:
            return v.strftime("%d/%m/%Y"), False
        except ValueError:
            return str(v), False
    if isinstance(v, bool):
        return ("oui" if v else "non"), False
    if isinstance(v, int):
        return fmt(v), True
    if isinstance(v, float):
        return fmt(v, 0 if float(v).is_integer() else 2), True
    return str(v), False


def tableau(df: pd.DataFrame, request=None, *, param: str = "p", taille: int = 100, formats: dict | None = None,
            index: str | None = None, styles=None, liens: dict | None = None) -> dict:
    """Contexte d'un tableau paginé (gabarit interface/_tableau.html).

    formats : {colonne: nombre de décimales | "pct"} ; index : nom de la colonne où montrer l'index
    (ex. « Ligne » : numéro de ligne Excel) ; styles(ligne, colonne, valeur) -> classe CSS de la cellule ;
    liens : {colonne: fonction(valeur) -> URL}."""
    formats = formats or {}
    total = len(df)
    pages = max(1, -(-total // taille)) if taille else 1
    page = 1
    if request is not None:
        try:
            page = min(max(1, int(request.GET.get(param, 1))), pages)
        except ValueError:
            page = 1
    debut = (page - 1) * taille if taille else 0
    morceau = df.iloc[debut:debut + taille] if taille else df
    colonnes = ([index] if index else []) + [str(c) for c in df.columns]
    numeriques = {str(c) for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and df[c].dtype != bool}
    lignes = []
    for idx, ligne in zip(morceau.index, morceau.itertuples(index=False, name=None)):
        cellules = []
        valeurs = dict(zip(df.columns, ligne)) if styles else None
        if index:
            cellules.append({"texte": fmt(idx) if isinstance(idx, (int, float)) else str(idx),
                             "num": isinstance(idx, (int, float)),
                             "classe": "idx"})
        for col, v in zip(df.columns, ligne):
            texte, num = _cellule(v, str(col), formats)
            cellule = {"texte": texte, "num": num or str(col) in numeriques,
                       "classe": styles(valeurs, str(col), v) if styles else ""}
            if liens and str(col) in liens and texte:
                cellule["lien"] = liens[str(col)](v)
            cellules.append(cellule)
        lignes.append(cellules)

    def url(p: int) -> str:
        q = request.GET.copy() if request is not None else {}
        q[param] = p
        return "?" + urlencode(q, doseq=True) if request is not None else f"?{param}={p}"

    return {"colonnes": colonnes, "lignes": lignes, "total": total, "page": page, "pages": pages,
            "debut": debut + 1 if total else 0, "fin": debut + len(morceau),
            "precedente": url(page - 1) if page > 1 else "", "suivante": url(page + 1) if page < pages else "",
            "numeriques": numeriques}


def onglets(request, titres: list[str], param: str = "onglet") -> tuple[int, list[dict]]:
    """Onglets en liens (?onglet=i) : renvoie (onglet choisi, liens)."""
    try:
        choisi = min(max(0, int(request.GET.get(param, 0))), max(len(titres) - 1, 0))
    except ValueError:
        choisi = 0
    liens = []
    for i, t in enumerate(titres):
        q = request.GET.copy()
        q[param] = i
        for p in [k for k in q if k == "p" or k.startswith("p_")]:
            q.pop(p)
        liens.append({"titre": t, "url": "?" + q.urlencode(), "actif": i == choisi})
    return choisi, liens


def multi(request, cle: str) -> list[str]:
    return [v for v in request.GET.getlist(cle) if v != ""]


# ------------------------------------------------------------------ téléchargements
def fichier(contenu: bytes, nom: str, mime: str = XLSX) -> HttpResponse:
    r = HttpResponse(contenu, content_type=mime)
    r["Content-Disposition"] = content_disposition_header(True, nom)
    r["Cache-Control"] = "no-store"
    return r


def barres(df: pd.DataFrame, x: str, y: str, couleur: str = INFORMATION.couleur, decimales: int = 0) -> list[dict]:
    """Graphique en barres horizontales (gabarit interface/_barres.html)."""
    maxi = float(df[y].max()) if len(df) and pd.notna(df[y].max()) else 0.0
    return [{"libelle": "" if pd.isna(a) else (a.strftime("%d/%m/%Y") if hasattr(a, "strftime") else str(a)),
             "valeur": fmt(b, decimales),
             "largeur": f"{(float(b) / maxi * 100) if maxi > 0 and pd.notna(b) else 0:.1f}",
             "couleur": couleur}
            for a, b in zip(df[x], df[y])]
