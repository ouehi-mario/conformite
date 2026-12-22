"""Mise en page PDF du rapport de suivi de traçabilité (reportlab, A4 paysage).

Polices standard du PDF (Helvetica) : les caractères hors Windows-1252 sont remplacés (« ≥ » → « >= »)."""

from __future__ import annotations

import datetime as dt
import io
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import CondPageBreak, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from traca.domaine.rapport_suivi import (COLS_LOTS, EXCEDENT, NB_LIVRAISONS, OBS_ALERTE, OBS_DEPASSEMENT, OBS_HORS,
                                        RESTE, Rapport)
from traca.domaine.suivi_traca import SEUIL

PRINCIPALE = colors.HexColor("#A52548")   # couleur principale de la charte (rouge cacao)
PRINCIPALE_CLAIR = colors.HexColor("#F6E8EC")
ENCRE = colors.HexColor("#1F2A44")
GRIS = colors.HexColor("#5B6080")
FILET = colors.HexColor("#DADCE3")
FOND_PAGE = colors.white                  # arrière-plan des pages : blanc
CELLULE = colors.white                    # tableaux en blanc
FOND = colors.HexColor("#F5F6F8")         # une ligne sur deux (par producteur / par lot) : gris très clair
# Deux couleurs seulement : la couleur principale (titres, en-têtes, dépassement, hors registre) et l'orange
# (alerte), assez foncé pour un contraste d'au moins 4,5:1 sur le blanc (WCAG AA) ; le reste en gris.
ORANGE = colors.HexColor("#9A5700")

PAGE = landscape(A4)
MARGE_COTE, MARGE_HAUT, MARGE_BAS = 1.4 * cm, 1.3 * cm, 1.8 * cm
LARGEUR_UTILE = PAGE[0] - 2 * MARGE_COTE - 12   # cadre de page moins ses marges intérieures (6 pt de chaque côté)
PLACE_MIN_SECTION = 4 * cm   # une section qui commence avec moins de place passe à la page suivante


def _largeurs(proportions: list[float]) -> list[float]:
    """Largeurs de colonnes ramenées à toute la largeur utile : tous les tableaux ont les mêmes bords."""
    total = sum(proportions)
    return [LARGEUR_UTILE * p / total for p in proportions]

_REMPLACE = {"≥": ">=", "≤": "<=", "→": "->", "\u202f": " ", "\u2009": " ", "≠": "<>"}


def _sur(texte) -> str:
    """Texte affichable en Helvetica (Windows-1252) et sans balise XML."""
    s = "" if texte is None or (not isinstance(texte, str) and pd.isna(texte)) else str(texte)
    for a, b in _REMPLACE.items():
        s = s.replace(a, b)
    return escape(s.encode("cp1252", "replace").decode("cp1252"))


def _kg(v) -> str:
    if v is None or pd.isna(v):
        return ""
    return f"{float(v):,.0f}".replace(",", " ")


def _pct(v) -> str:
    return "" if v is None or pd.isna(v) else f"{float(v) * 100:.1f} %".replace(".", ",")


def _date(v) -> str:
    return "" if v is None or pd.isna(v) else pd.Timestamp(v).strftime("%d/%m/%Y")


def _styles():
    base = getSampleStyleSheet()
    return {
        "titre": ParagraphStyle("titre", parent=base["Title"], fontSize=18, textColor=PRINCIPALE, spaceAfter=2,
                                alignment=0),
        "sous_titre": ParagraphStyle("st", parent=base["Normal"], fontSize=11, textColor=GRIS, spaceAfter=8),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontSize=13, spaceBefore=12, spaceAfter=4,
                             textColor=PRINCIPALE),
        "texte": ParagraphStyle("t", parent=base["Normal"], fontSize=9, leading=12, textColor=ENCRE),
        "note": ParagraphStyle("n", parent=base["Normal"], fontSize=8, leading=10, textColor=GRIS),
        "cellule": ParagraphStyle("c", parent=base["Normal"], fontSize=7.5, leading=9),
        "cellule_d": ParagraphStyle("cd", parent=base["Normal"], fontSize=7.5, leading=9, alignment=TA_RIGHT),
        "entete": ParagraphStyle("e", parent=base["Normal"], fontSize=7.5, leading=9, textColor=colors.white,
                                 fontName="Helvetica-Bold"),
        "entete_d": ParagraphStyle("ed", parent=base["Normal"], fontSize=7.5, leading=9, textColor=colors.white,
                                   fontName="Helvetica-Bold", alignment=TA_RIGHT),
    }


def _synthese(rap: Rapport, st: dict) -> Table:
    s = rap.synthese
    debut, fin = s["periode"]
    lignes = [
        ("Producteurs ayant livré", _kg(s["producteurs_livreurs"]),
         "Volume livré (toutes livraisons)", f"{_kg(s['volume_livre'])} kg"),
        ("Lots d'export", _kg(s["lots"]), "Période de livraison",
         f"{_date(debut)} au {_date(fin)}" if pd.notna(debut) else "-"),
        ("Planteurs au registre", _kg(s["planteurs_registre"]),
         "Estimation du registre", f"{_kg(s['estimation_registre'])} kg"),
        ("Livré par les planteurs du registre", f"{_kg(s['livre_registre'])} kg",
         "% livré / estimation", _pct(s["taux_global"])),
        (f"En alerte ({_pct(SEUIL).replace(',0', '')} à 100 %)", _kg(s["alerte_producteurs"]),
         "Volume livré par ces producteurs", f"{_kg(s['alerte_volume'])} kg"),
        ("En dépassement (plus de 100 %)", _kg(s["depassement_producteurs"]),
         "Volume livré / excédent", f"{_kg(s['depassement_volume'])} kg / {_kg(s['depassement_excedent'])} kg"),
        ("Hors registre", _kg(s["hors_producteurs"]) if rap.registre_charge else "registre non chargé",
         "Volume livré hors registre", f"{_kg(s['hors_volume'])} kg" if rap.registre_charge else "-"),
        ("Livrés sans estimation au registre", _kg(s["sans_estimation"]), "", ""),
    ]
    data = [[Paragraph(_sur(a), st["texte"]), Paragraph(f"<b>{_sur(b)}</b>", st["texte"]),
             Paragraph(_sur(c), st["texte"]), Paragraph(f"<b>{_sur(d)}</b>", st["texte"])] for a, b, c, d in lignes]
    t = Table(data, colWidths=_largeurs([6.2, 3.6, 6.2, 6.4]), hAlign="LEFT")
    style = [("BOX", (0, 0), (-1, -1), 0.6, FILET), ("INNERGRID", (0, 0), (-1, -1), 0.3, FILET),
             ("BACKGROUND", (0, 0), (-1, -1), CELLULE),
             ("BACKGROUND", (0, 0), (0, -1), PRINCIPALE_CLAIR), ("BACKGROUND", (2, 0), (2, -1), PRINCIPALE_CLAIR),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    for i, couleur in ((4, ORANGE), (5, PRINCIPALE), (6, PRINCIPALE)):
        style.append(("TEXTCOLOR", (1, i), (1, i), couleur))
    t.setStyle(TableStyle(style))
    return t


def _tableau(df: pd.DataFrame, colonnes: list[str], largeurs: list[float], couleur, st: dict,
             groupe: str, nombres: set[str], pourcents: set[str], dates: set[str], repetees: set[str],
             teintes: dict[str, str] | None = None) -> Table:
    """Tableau d'une section, sur toute la largeur utile ; les colonnes « repetees » (infos du producteur ou du
    lot) ne sont écrites que sur la première ligne du groupe, un filet sépare les groupes et un groupe n'est
    jamais coupé entre deux pages (l'en-tête est répété en haut de chaque page). Un filet vertical sépare les
    infos du groupe du détail par lot ; les en-têtes des colonnes de chiffres sont alignés à droite."""
    alignes_d = nombres | pourcents | dates
    data = [[Paragraph(_sur(c), st["entete_d" if c in alignes_d else "entete"]) for c in colonnes]]
    detail = next((j for j, c in enumerate(colonnes) if c not in repetees), None)
    style = [("BACKGROUND", (0, 1), (-1, -1), CELLULE),
             ("BACKGROUND", (0, 0), (-1, 0), couleur), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("VALIGN", (0, 0), (-1, 0), "BOTTOM"),
             ("LINEBELOW", (0, -1), (-1, -1), 0.6, FILET), ("TOPPADDING", (0, 0), (-1, -1), 2),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("LEFTPADDING", (0, 0), (-1, -1), 4),
             ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    if detail:
        style += [("LINEBEFORE", (detail, 1), (detail, -1), 0.6, FILET), ("LEFTPADDING", (detail, 0), (detail, -1), 8)]
    precedent, fond, debut = None, False, 1
    for i, (_, r) in enumerate(df.iterrows(), start=1):
        nouveau = r[groupe] != precedent
        if nouveau and precedent is not None:
            style.append(("LINEABOVE", (0, i), (-1, i), 0.6, FILET))
            if i - 1 > debut:
                style.append(("NOSPLIT", (0, debut), (-1, i - 1)))
            debut = i
        if nouveau:
            fond = not fond
        if fond:
            style.append(("BACKGROUND", (0, i), (-1, i), FOND))
        ligne = []
        for c in colonnes:
            v = r[c]
            if c in repetees and not nouveau:
                txt = ""
            elif c in nombres:
                txt = _kg(v)
            elif c in pourcents:
                txt = _pct(v)
            elif c in dates:
                txt = _date(v)
            else:
                txt = _sur(v)
                if teintes and v in teintes:  # valeur colorée (type d'observation)
                    txt = f'<font color="{teintes[v]}"><b>{txt}</b></font>'
                ligne.append(Paragraph(f"<b>{txt}</b>" if c == groupe and nouveau else txt, st["cellule"]))
                continue
            ligne.append(Paragraph(_sur(txt), st["cellule_d"]))
        data.append(ligne)
        precedent = r[groupe]
    if len(data) - 1 > debut:
        style.append(("NOSPLIT", (0, debut), (-1, len(data) - 1)))
    t = Table(data, colWidths=_largeurs(largeurs), repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle(style))
    return t


def _section_registre(titre: str, explication: str, df: pd.DataFrame, extra: str, st: dict) -> list:
    n = df["Code planteur"].nunique() if len(df) else 0
    tete = [Paragraph(f"{_sur(titre)} ({_kg(n)} producteur{'s' if n > 1 else ''})", st["h2"]),
            Paragraph(_sur(explication), st["note"]), Spacer(1, 4)]
    if df.empty:
        return [KeepTogether(tete + [Paragraph("Aucun producteur.", st["texte"])])]
    colonnes = ["Code planteur", "Nom", "Section", "Estimation (kg)", "Livré total (kg)", NB_LIVRAISONS, "% LIV",
                extra, "N° lot", "Date de livraison", "Volume livré (kg)"]
    largeurs = [2.5, 4.0, 2.3, 2.2, 2.2, 1.6, 1.6, 2.2, 3.8, 2.1, 2.3]
    t = _tableau(df, colonnes, largeurs, PRINCIPALE, st, groupe="Code planteur",
                 nombres={"Estimation (kg)", "Livré total (kg)", NB_LIVRAISONS, extra, "Volume livré (kg)"},
                 pourcents={"% LIV"}, dates={"Date de livraison"},
                 repetees={"Code planteur", "Nom", "Section", "Estimation (kg)", "Livré total (kg)", NB_LIVRAISONS,
                           "% LIV", extra})
    return tete + [t]


def _section_lots(rap: Rapport, st: dict) -> list:
    df = rap.lots
    n = df["N° lot"].nunique() if len(df) else 0
    tete = [Paragraph(f"Synthèse par lot ({_kg(n)} lot{'s' if n > 1 else ''} concerné{'s' if n > 1 else ''})",
                      st["h2"]),
            Paragraph("Pour chaque lot où livre au moins un producteur signalé : une ligne par type d'observation, "
                      "avec les producteurs, le volume et les sacs concernés, à côté du volume et des sacs de tout "
                      "le lot. Date du lot : première livraison du lot.", st["note"]), Spacer(1, 4)]
    if df.empty:
        return [KeepTogether(tete + [Paragraph("Aucun lot concerné.", st["texte"])])]
    teintes = {OBS_DEPASSEMENT: f"#{PRINCIPALE.hexval()[2:]}", OBS_ALERTE: f"#{ORANGE.hexval()[2:]}",
               OBS_HORS: f"#{PRINCIPALE.hexval()[2:]}"}
    t = _tableau(df, COLS_LOTS, [4.4, 2.4, 4.6, 2.2, 3.0, 2.6, 3.4, 2.6], PRINCIPALE, st, groupe="N° lot",
                 nombres={"Producteurs", "Volume concerné (kg)", "Nb sacs concernés", "Volume total du lot (kg)",
                          "Nb sacs du lot"},
                 pourcents=set(), dates={"Date du lot"},
                 repetees={"N° lot", "Date du lot", "Volume total du lot (kg)", "Nb sacs du lot"}, teintes=teintes)
    return tete + [t]


def _section_hors(rap: Rapport, st: dict) -> list:
    df = rap.hors_registre
    n = df["Code planteur livré"].nunique() if len(df) else 0
    tete = [Paragraph(f"Producteurs hors registre ({_kg(n)} producteur{'s' if n > 1 else ''})", st["h2"]),
            Paragraph("Producteurs présents dans les livraisons mais absents du registre chargé. Le code "
                      "suggéré est un code du registre qui pourrait correspondre (plantation livrée ou code très "
                      "proche) : il reste à vérifier.", st["note"]), Spacer(1, 4)]
    if not rap.registre_charge:
        return [KeepTogether(tete + [Paragraph("Registre non chargé : contrôle impossible.", st["texte"])])]
    if df.empty:
        return [KeepTogether(tete + [Paragraph("Aucun producteur hors registre.", st["texte"])])]
    colonnes = ["Code planteur livré", "Code(s) plantation", "Livré total (kg)", NB_LIVRAISONS,
                "Code registre suggéré", "N° lot", "Date de livraison", "Volume livré (kg)"]
    t = _tableau(df, colonnes, [3.0, 4.8, 2.4, 1.7, 3.2, 4.2, 2.3, 2.4], PRINCIPALE, st, groupe="Code planteur livré",
                 nombres={"Livré total (kg)", NB_LIVRAISONS, "Volume livré (kg)"}, pourcents=set(),
                 dates={"Date de livraison"},
                 repetees={"Code planteur livré", "Code(s) plantation", "Livré total (kg)", NB_LIVRAISONS,
                           "Code registre suggéré"})
    return tete + [t]


def _elements(rap: Rapport, sources: list[tuple[str, str]], st: dict) -> list:
    seuil = _pct(SEUIL).replace(",0", "")
    elements = [Paragraph("Rapport de suivi de traçabilité", st["titre"]),
                Paragraph(_sur(rap.titre), st["sous_titre"])]
    for libelle, fichier in sources:
        if fichier:
            elements.append(Paragraph(f"<b>{_sur(libelle)} :</b> {_sur(fichier)}", st["note"]))
    elements += [Spacer(1, 8), Paragraph("Synthèse", st["h2"]), _synthese(rap, st)]
    # chaque section commence sur une nouvelle page s'il reste trop peu de place (pas de titre seul en bas de page)
    elements += [CondPageBreak(PLACE_MIN_SECTION)] + _section_lots(rap, st)
    elements += [CondPageBreak(PLACE_MIN_SECTION)] + _section_registre(
        "Producteurs en dépassement : plus de 100 % de l'estimation", "Producteurs du registre qui ont livré plus "
        "que leur estimation. Excédent = livré total - estimation. Une ligne par lot livré.",
        rap.depassement, EXCEDENT, st)
    elements += [CondPageBreak(PLACE_MIN_SECTION)] + _section_registre(
        f"Producteurs en alerte : {seuil} à 100 % de l'estimation", f"Producteurs du registre qui ont déjà livré "
        f"au moins {seuil} de leur estimation, sans la dépasser. Reste à livrer = estimation - livré total. "
        "Une ligne par lot livré.", rap.alerte, RESTE, st)
    elements += [CondPageBreak(PLACE_MIN_SECTION)] + _section_hors(rap, st)
    elements += [Spacer(1, 10), Paragraph(
        "Date de livraison : première livraison du producteur dans le lot. Estimation : estimation du registre "
        "(surface × rendement moyen quand elle est absente). % LIV = livré total ÷ estimation. Nb livraisons : "
        "nombre de lots dans lesquels le producteur a livré (NBRE DE LIVRAISON du SUIVI TRACA).", st["note"])]
    return elements


def rendre(rap: Rapport, sources: list[tuple[str, str]], genere_le: dt.datetime, compresser: bool = True,
           logo: str | Path | None = None) -> bytes:
    """PDF du rapport. sources : [(libellé, fichier)] affichés sous le titre ; logo : image (PNG) placée en
    haut à droite de la première page, si le fichier existe. Pied de page sans couleur (filet et texte gris),
    pagination « page n / N » (le document est mis en page deux fois pour connaître N)."""
    st = _styles()
    pied = _sur(f"Rapport de suivi de traçabilité · généré le {genere_le:%d/%m/%Y à %H:%M}").replace("&amp;", "&")
    total = {"pages": 0}

    def _page(canvas, doc):
        canvas.saveState()
        largeur = doc.pagesize[0]
        canvas.setFillColor(FOND_PAGE)   # arrière-plan de toute la page, dessiné avant le contenu
        canvas.rect(0, 0, largeur, doc.pagesize[1], stroke=0, fill=1)
        canvas.setStrokeColor(FILET)   # pied de page sans couleur : un filet gris et le texte en gris
        canvas.setLineWidth(0.6)
        canvas.line(doc.leftMargin, 0.95 * cm, largeur - doc.rightMargin, 0.95 * cm)
        canvas.setFillColor(GRIS)
        canvas.setFont("Helvetica", 8)
        canvas.drawString(doc.leftMargin, 0.42 * cm, pied)
        numero = f"page {doc.page} / {total['pages']}" if total["pages"] else f"page {doc.page}"
        canvas.drawRightString(largeur - doc.rightMargin, 0.42 * cm, numero)
        canvas.restoreState()

    def _premiere_page(canvas, doc):
        _page(canvas, doc)   # fond de page d'abord, le logo par-dessus
        if logo is not None and Path(logo).is_file():
            largeur = 5.2 * cm
            img = ImageReader(str(logo))
            w, h = img.getSize()
            hauteur = largeur * h / w
            canvas.drawImage(img, doc.pagesize[0] - doc.rightMargin - largeur,
                             doc.pagesize[1] - 0.9 * cm - hauteur, largeur, hauteur, mask="auto")

    def _construire() -> tuple[bytes, int]:
        tampon = io.BytesIO()
        doc = SimpleDocTemplate(tampon, pagesize=PAGE, leftMargin=MARGE_COTE, rightMargin=MARGE_COTE,
                                topMargin=MARGE_HAUT, bottomMargin=MARGE_BAS, title="Rapport de suivi de traçabilité",
                                author="Traçabilité cacao", pageCompression=1 if compresser else 0)
        doc.build(_elements(rap, sources, st), onFirstPage=_premiere_page, onLaterPages=_page)
        return tampon.getvalue(), doc.page

    _, total["pages"] = _construire()   # 1re passe : nombre de pages
    data, _ = _construire()
    return data
