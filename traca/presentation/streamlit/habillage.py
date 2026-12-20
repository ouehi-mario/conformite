"""Habillage visuel inspiré du modèle de tableau de bord (thème clair, cartes blanches,
cartes indicateurs en dégradé rose / violet / bleu / orange, frise d'activités).

Les cartes en dégradé, les mini-statistiques et la frise sont dessinées en HTML/SVG (st.html) ;
les cartes blanches sont des st.container(key="carte-…") stylés par le CSS de app.py.
"""

from __future__ import annotations

import base64
import hashlib
import html
from dataclasses import dataclass
from typing import Iterable

import streamlit as st

# ------------------------------------------------------------------ couleurs de l'application (un seul endroit)
# .streamlit/config.toml ne peut pas importer ce fichier : sa section [theme] reprend ces valeurs, et
# tests/test_couleurs.py vérifie qu'elles sont identiques et que les textes atteignent le contraste WCAG AA.
ACTION, ACTION_FIN = "#EC4899", "#A855F7"   # rose (dégradé) : boutons uniquement
ENCRE = "#1F2A44"            # titres, en-têtes de tableau, onglet et pastille sélectionnés (primaryColor)
TEXTE = "#3A3F63"            # texte courant
TEXTE_SECONDAIRE = "#4B5563"  # descriptions, légendes, dates : 7,1:1 sur le fond de page (AA : 4,5:1)
FOND = "#F7F8FA"


@dataclass(frozen=True)
class Statut:
    couleur: str   # barres, pastilles, graphiques
    texte: str     # même teinte, foncée pour écrire en couleur (contraste WCAG AA)
    icone: str     # la couleur n'est jamais seule : icône et libellé l'accompagnent
    libelle: str
    nom: str       # nom de la couleur pour Streamlit (delta_color, st.badge, :green[…])


CONFORME = Statut("#2E7D32", "#1B5E20", "✓", "Conforme", "green")
A_VERIFIER = Statut("#E08A00", "#8A4B00", "⚠", "À vérifier", "orange")
ANOMALIE = Statut("#C62828", "#B71C1C", "✕", "Anomalie", "red")
INFORMATION = Statut("#1565C0", "#0D47A1", "ℹ", "Information", "blue")
NEUTRE = Statut("#8A8FA8", TEXTE_SECONDAIRE, "", "", "gray")
STATUTS = {s.nom: s for s in (CONFORME, A_VERIFIER, ANOMALIE, INFORMATION, NEUTRE)}

CSS = f"""
<style>
:root {{
    --lec-action: {ACTION}; --lec-action-fin: {ACTION_FIN};
    --lec-encre: {ENCRE}; --lec-texte: {TEXTE}; --lec-texte-secondaire: {TEXTE_SECONDAIRE};
}}
""" + """
/* ---------- cartes blanches (conteneurs st.container(key="carte-…")) ---------- */
[class*="st-key-carte"] {
    background: #FFFFFF;
    border: 1px solid #E5E7EB;
    border-radius: 12px;
    box-shadow: 0 1px 4px rgba(31, 42, 68, 0.04);
    padding: 20px;
}
.lec-titre-carte { font-weight: 600; font-size: 0.95rem; color: var(--lec-encre); margin: 0; }
.lec-sous-titre { font-size: 0.8rem; color: var(--lec-texte-secondaire); margin: 0.1rem 0 0 0; }

/* ---------- charte : titres, boutons, barre latérale ---------- */
h1 { color: var(--lec-encre) !important; font-weight: 700 !important; }
/* Le rose (dégradé rose -> violet) est réservé aux boutons principaux. Ailleurs (onglets, pastilles, cases,
   bascules), primaryColor est l'encre marine : voir .streamlit/config.toml. */
[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-primaryFormSubmit"] {
    background: linear-gradient(90deg, var(--lec-action) 0%, var(--lec-action-fin) 100%) !important;
    border: none !important;
}
[data-testid="stBaseButton-primary"]:hover,
[data-testid="stBaseButton-primaryFormSubmit"]:hover { filter: brightness(1.06); }
/* Élément actif du menu : fond gris-bleu clair (secondaryBackgroundColor de [theme.sidebar]) arrondi. */
[data-testid="stSidebarNavLink"] { border-radius: 8px; }
/* Libellés secondaires en 12-13 px gris foncé (contraste WCAG AA). */
[data-testid="stCaptionContainer"] { font-size: 0.8rem; color: var(--lec-texte-secondaire); }
.lec-date { font-size: 0.8rem; color: var(--lec-texte-secondaire); margin: 0 0 -0.4rem 0; text-transform: none; }
.lec-campagne { font-size: 0.75rem; color: var(--lec-texte-secondaire); padding: 0 0.5rem; }

/* ---------- accueil : cartes en grille (4, puis 2, puis 1 colonne selon la largeur) ---------- */
[class*="st-key-grille"] [data-testid="stHorizontalBlock"] { flex-wrap: wrap; gap: 1rem; }
[class*="st-key-grille"] [data-testid="stColumn"] { flex: 1 1 calc(25% - 1rem) !important; min-width: 210px; }
@media (max-width: 1100px) {
    [class*="st-key-grille"] [data-testid="stColumn"] { flex-basis: calc(50% - 1rem) !important; }
}
@media (max-width: 640px) {
    [class*="st-key-grille"] [data-testid="stColumn"] { flex-basis: 100% !important; }
}


/* ---------- cartes indicateurs en dégradé ---------- */
.lec-grille { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 1.25rem; }
@media (max-width: 1100px) { .lec-grille { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 640px)  { .lec-grille { grid-template-columns: 1fr; } }
.lec-carte {
    position: relative; overflow: hidden; border-radius: 6px; color: #FFFFFF;
    padding: 1.1rem 1.2rem; min-height: 8.2rem;
    box-shadow: 0 6px 16px rgba(58, 63, 99, 0.12);
    font-family: inherit;
}
.lec-rose   { background: linear-gradient(135deg, #F25287 0%, #C056B9 100%); }
.lec-violet { background: linear-gradient(135deg, #9A62DD 0%, #5E4FCF 100%); }
.lec-bleu   { background: linear-gradient(135deg, #3CC6EE 0%, #5C8BE9 100%); }
.lec-orange { background: linear-gradient(135deg, #FDB43A 0%, #F7704F 100%); }
.lec-carte .lec-libelle { font-size: 0.8rem; font-weight: 500; opacity: 0.95; }
.lec-carte .lec-valeur  { font-size: 1.55rem; font-weight: 600; line-height: 1.2; }
.lec-carte .lec-detail  { font-size: 0.68rem; opacity: 0.85; }
.lec-ligne { display: flex; align-items: flex-end; justify-content: space-between; gap: 0.6rem; margin-top: 1rem; }
.lec-droite { text-align: right; }
.lec-svg { display: inline-block; flex: none; }
.lec-vague { position: absolute; left: 0; right: 0; bottom: 0; width: 100%; height: 55%; display: block; }
.lec-pastille {
    display: inline-block; background: #FFFFFF; color: #5C8BE9; border-radius: 3px;
    font-size: 0.68rem; font-weight: 500; padding: 0.2rem 0.55rem;
}

/* ---------- mini-statistiques à pastille ronde ---------- */
.lec-minis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); border-top: 1px solid #EEF0F6;
             margin-top: 0.6rem; }
@media (max-width: 900px) { .lec-minis { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.lec-mini { display: flex; align-items: center; gap: 0.7rem; padding: 0.9rem 0.6rem; }
.lec-mini + .lec-mini { border-left: 1px solid #EEF0F6; }
.lec-rond { flex: none; width: 2rem; height: 2rem; border-radius: 50%; display: flex;
            align-items: center; justify-content: center; }
.lec-mini .lec-libelle { font-size: 0.7rem; color: var(--lec-texte-secondaire); }
.lec-mini .lec-valeur  { font-size: 0.9rem; font-weight: 600; color: var(--lec-texte); }

/* ---------- pourcentages sous l'anneau ---------- */
.lec-pourcents { display: flex; justify-content: space-around; text-align: left; }
.lec-pourcents .lec-valeur { font-size: 1.45rem; font-weight: 600; color: var(--lec-texte); }
.lec-pourcents .lec-valeur sup { font-size: 0.7rem; }
.lec-pourcents .lec-libelle { font-size: 0.72rem; color: var(--lec-texte-secondaire); }
.lec-point { display: inline-block; width: 0.5rem; height: 0.5rem; border-radius: 50%; margin-right: 0.3rem; }

/* ---------- frise des activités ---------- */
.lec-frise { position: relative; margin-top: 0.6rem; }
.lec-evt { display: grid; grid-template-columns: 5.2rem 2.2rem 1fr; align-items: start; min-height: 3.6rem; }
.lec-evt .lec-quand { font-size: 0.7rem; color: var(--lec-texte-secondaire); padding-top: 0.45rem; }
.lec-evt .lec-axe { position: relative; display: flex; justify-content: center; height: 100%; }
.lec-evt .lec-axe::before { content: ""; position: absolute; top: 0; bottom: -0.2rem; width: 1px; background: #E6E8F0; }
.lec-evt:last-child .lec-axe::before { bottom: 50%; }
.lec-evt .lec-rond { position: relative; width: 1.6rem; height: 1.6rem; }
.lec-evt .lec-quoi { font-size: 0.85rem; font-weight: 500; color: var(--lec-texte); padding-top: 0.3rem; }
.lec-evt .lec-qui  { font-size: 0.72rem; color: var(--lec-texte-secondaire); }
.lec-evt .lec-qui b { color: var(--lec-texte); font-weight: 600; }
</style>
"""

# --------------------------------------------------------------------- mini-graphiques SVG
# st.html retire les balises <svg> et <img> mais garde <style> : chaque dessin devient l'image de
# fond (data URI) d'une classe CSS, déclarée dans un <style> envoyé avec le même bloc HTML.
_REGLES: list[str] = []


def _img(svg: str, w: int | None = None, h: int | None = None, cls: str = "") -> str:
    if "xmlns=" not in svg:
        svg = svg.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    nom = f"lec-svg-{hashlib.md5(b64.encode()).hexdigest()[:10]}"
    _REGLES.append(f'.{nom}{{background:url("data:image/svg+xml;base64,{b64}") center / 100% 100% no-repeat;}}')
    taille = (f' style="width:{w}px;height:{h}px"' if w and h else "")
    return f'<span class="lec-svg {nom} {cls}"{taille}></span>'


def _avec_css(contenu: str) -> str:
    """Ajoute au bloc HTML les règles CSS des dessins créés depuis le dernier appel."""
    regles = "".join(_REGLES)
    _REGLES.clear()
    return (f"<style>{regles}</style>" if regles else "") + contenu


def _points(vals: list[float], w: float, h: float, marge: float = 4) -> list[tuple[float, float]]:
    vals = [float(v) for v in vals] or [0.0]
    if len(vals) == 1:
        vals = vals * 2
    lo, hi = min(vals), max(vals)
    etendue = (hi - lo) or 1.0
    pas = w / (len(vals) - 1)
    return [(i * pas, marge + (h - 2 * marge) * (1 - (v - lo) / etendue)) for i, v in enumerate(vals)]


def _courbe(pts: list[tuple[float, float]]) -> str:
    """Chemin lissé (Catmull-Rom -> Bézier) passant par les points."""
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(len(pts) - 1):
        p0 = pts[i - 1] if i else pts[i]
        p1, p2 = pts[i], pts[i + 1]
        p3 = pts[i + 2] if i + 2 < len(pts) else p2
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    return d


def svg_barres(vals: Iterable[float], w: int = 64, h: int = 40) -> str:
    vals = [max(float(v), 0.0) for v in vals][-8:] or [0.0]
    hi = max(vals) or 1.0
    n = len(vals)
    larg = w / n * 0.55
    barres = "".join(
        f'<rect x="{i * w / n:.1f}" y="{h - h * v / hi:.1f}" width="{larg:.1f}" height="{h * v / hi:.1f}" '
        f'fill="#FFFFFF" opacity="0.9"/>' for i, v in enumerate(vals))
    return _img(f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">{barres}</svg>',
                w, h)


def svg_vague(vals: Iterable[float], w: int = 300, h: int = 70) -> str:
    pts = _points(list(vals), w, h, marge=10)
    d = _courbe(pts)
    return _img(f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" preserveAspectRatio="none">'
                f'<path d="{d} L{w},{h} L0,{h} Z" fill="#FFFFFF" opacity="0.22"/>'
                f'<path d="{d}" fill="none" stroke="#FFFFFF" stroke-opacity="0.45" stroke-width="1.5"/></svg>',
                cls="lec-vague")


def svg_ligne(vals: Iterable[float], w: int = 120, h: int = 44) -> str:
    pts = _points(list(vals)[-14:], w, h, marge=5)
    d = _courbe(pts)
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    return _img(f'<svg width="{w + 8}" height="{h}" viewBox="-4 0 {w + 8} {h}">'
                f'<path d="{d}" fill="none" stroke="#FFFFFF" stroke-width="2"/>'
                f'<circle cx="{x0:.1f}" cy="{y0:.1f}" r="3" fill="#FFFFFF"/>'
                f'<circle cx="{x1:.1f}" cy="{y1:.1f}" r="3" fill="#FFFFFF"/></svg>',
                w + 8, h)


# --------------------------------------------------------------------- blocs


def _e(x) -> str:
    return html.escape(str(x))


def cartes_degradees(rose: dict, violet: dict, bleu: dict, orange: dict) -> None:
    """Quatre cartes : chaque dict a libelle, valeur, detail et serie (valeurs du mini-graphique)."""
    st.html(_avec_css(f"""
<div class="lec-grille">
  <div class="lec-carte lec-rose">
    <div class="lec-libelle">{_e(rose['libelle'])}</div>
    <div class="lec-ligne">{svg_barres(rose['serie'])}
      <div class="lec-droite"><div class="lec-valeur">{_e(rose['valeur'])}</div>
      <div class="lec-detail">{_e(rose['detail'])}</div></div></div>
  </div>
  <div class="lec-carte lec-violet">
    <div class="lec-libelle">{_e(violet['libelle'])}</div>
    <div class="lec-valeur">{_e(violet['valeur'])}</div>
    <div class="lec-detail">{_e(violet['detail'])}</div>
    {svg_vague(violet['serie'])}
  </div>
  <div class="lec-carte lec-bleu">
    <div class="lec-libelle">{_e(bleu['libelle'])}</div>
    <div class="lec-valeur">{_e(bleu['valeur'])}</div>
    <div class="lec-ligne"><span class="lec-pastille">{_e(bleu['detail'])}</span>{svg_ligne(bleu['serie'])}</div>
  </div>
  <div class="lec-carte lec-orange">
    <div class="lec-libelle">{_e(orange['libelle'])}</div>
    <div class="lec-ligne">{svg_barres(orange['serie'])}
      <div class="lec-droite"><div class="lec-valeur">{_e(orange['valeur'])}</div>
      <div class="lec-detail">{_e(orange['detail'])}</div></div></div>
  </div>
</div>"""))


_GLYPHES = {
    # petits pictogrammes blancs (SVG 12×12)
    "groupe": '<circle cx="6" cy="4" r="2.2"/><path d="M1.5 11c0-2.6 2-4 4.5-4s4.5 1.4 4.5 4z"/>',
    "camion": '<path d="M0.5 3h7v5.5h-7z M8 5h2.2l1.3 1.8v1.7H8z"/><circle cx="3" cy="9.6" r="1.2"/><circle cx="9.5" cy="9.6" r="1.2"/>',
    "alerte": '<path d="M6 1l5.5 10h-11z"/>',
    "liste": '<path d="M1 2h10v1.6H1z M1 5.2h10v1.6H1z M1 8.4h10v1.6H1z"/>',
    "coche": '<path d="M1.5 6.2l1.4-1.4 2.2 2.2 4.9-4.9 1.4 1.4-6.3 6.3z"/>',
    "eclair": '<path d="M7 0.5L2 7h3.2L4.5 11.5 10 4.8H6.8z"/>',
    "boite": '<path d="M1 3.5L6 1l5 2.5v5L6 11 1 8.5z"/>',
}


def _rond(couleur: str, glyphe: str, taille: str = "2rem") -> str:
    return (f'<span class="lec-rond" style="background:{couleur};width:{taille};height:{taille}">'
            + _img(f'<svg width="12" height="12" viewBox="0 0 12 12" fill="#FFFFFF">'
                   f'{_GLYPHES.get(glyphe, _GLYPHES["coche"])}</svg>', 12, 12)
            + '</span>')


def mini_stats(items: list[tuple[str, str, str, str]]) -> None:
    """Rangée de mini-statistiques : (couleur, glyphe, libellé, valeur)."""
    cases = "".join(
        f'<div class="lec-mini">{_rond(c, g)}<div><div class="lec-libelle">{_e(lib)}</div>'
        f'<div class="lec-valeur">{_e(val)}</div></div></div>' for c, g, lib, val in items)
    st.html(_avec_css(f'<div class="lec-minis">{cases}</div>'))


def pourcentages(items: list[tuple[str, float, str]]) -> None:
    """Pourcentages sous l'anneau : (couleur, valeur 0-1, libellé)."""
    cases = "".join(
        f'<div><div class="lec-valeur">{v * 100:.0f}<sup>%</sup></div>'
        f'<div class="lec-libelle"><span class="lec-point" style="background:{c}"></span>{_e(lib)}</div></div>'
        for c, v, lib in items)
    st.html(f'<div class="lec-pourcents">{cases}</div>')


def frise(evenements: list[dict]) -> None:
    """Frise verticale : chaque dict a quand, titre, qui (en gras), quoi, couleur, glyphe."""
    lignes = "".join(
        f'<div class="lec-evt"><div class="lec-quand">{_e(e["quand"])}</div>'
        f'<div class="lec-axe">{_rond(e["couleur"], e["glyphe"], "1.6rem")}</div>'
        f'<div><div class="lec-quoi">{_e(e["titre"])}</div>'
        f'<div class="lec-qui"><b>{_e(e["qui"])}</b> {_e(e["quoi"])}</div></div></div>'
        for e in evenements)
    st.html(_avec_css(f'<div class="lec-frise">{lignes}</div>'))


def entete_carte(titre: str, sous_titre: str = "") -> None:
    st.html(f'<p class="lec-titre-carte">{_e(titre)}</p>'
            + (f'<p class="lec-sous-titre">{_e(sous_titre)}</p>' if sous_titre else ""))
