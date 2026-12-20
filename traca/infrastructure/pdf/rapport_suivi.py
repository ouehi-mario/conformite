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
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from traca.domaine.rapport_suivi import (COLS_LOTS, EXCEDENT, OBS_ALERTE, OBS_DEPASSEMENT, OBS_HORS, RESTE,
                                        Rapport)
from traca.domaine.suivi_traca import SEUIL

PRINCIPALE = colors.HexColor("#A52548")   # couleur principale de la charte (rouge cacao)
PRINCIPALE_CLAIR = colors.HexColor("#F6E8EC")
ENCRE = colors.HexColor("#1F2A44")
GRIS = colors.HexColor("#5B6080")
FILET = colors.HexColor("#D5D8E3")
FOND = colors.HexColor("#F4F5F9")
ORANGE = colors.HexColor("#E08A00")
ROUGE = colors.HexColor("#C62828")
VIOLET = colors.HexColor("#6A1B9A")

PAGE = landscape(A4)
MARGE_COTE, MARGE_HAUT, MARGE_BAS = 1.4 * cm, 1.3 * cm, 1.8 * cm
LARGEUR_UTILE = PAGE[0] - 2 * MARGE_COTE - 12    # cadre de page moins ses marges intérieures (6 pt)
HAUTEUR_UTILE = PAGE[1] - MARGE_HAUT - MARGE_BAS - 12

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


def _date_courte(v) -> str:
    return "" if v is None or pd.isna(v) else pd.Timestamp(v).strftime("%d/%m/%y")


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
    t = Table(data, colWidths=[6.2 * cm, 3.6 * cm, 6.2 * cm, 6.4 * cm], hAlign="LEFT")
    style = [("BOX", (0, 0), (-1, -1), 0.6, FILET), ("INNERGRID", (0, 0), (-1, -1), 0.3, FILET),
             ("BACKGROUND", (0, 0), (0, -1), PRINCIPALE_CLAIR), ("BACKGROUND", (2, 0), (2, -1), PRINCIPALE_CLAIR),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    for i, couleur in ((4, ORANGE), (5, ROUGE), (6, VIOLET)):
        style.append(("TEXTCOLOR", (1, i), (1, i), couleur))
    t.setStyle(TableStyle(style))
    return t


def _tableau(df: pd.DataFrame, colonnes: list[str], largeurs: list[float], couleur, st: dict,
             groupe: str, nombres: set[str], pourcents: set[str], dates: set[str], repetees: set[str],
             teintes: dict[str, str] | None = None) -> Table:
    """Tableau d'une section ; les colonnes « repetees » (infos du producteur) ne sont écrites que sur la
    première ligne de chaque producteur, et un filet sépare les producteurs."""
    data = [[Paragraph(_sur(c), st["entete"]) for c in colonnes]]
    style = [("BACKGROUND", (0, 0), (-1, 0), couleur), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LINEBELOW", (0, -1), (-1, -1), 0.6, FILET), ("TOPPADDING", (0, 0), (-1, -1), 2),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("LEFTPADDING", (0, 0), (-1, -1), 3),
             ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    precedent, fond = None, False
    for i, (_, r) in enumerate(df.iterrows(), start=1):
        nouveau = r[groupe] != precedent
        if nouveau and precedent is not None:
            style.append(("LINEABOVE", (0, i), (-1, i), 0.6, FILET))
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
    t = Table(data, colWidths=[w * cm for w in largeurs], repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle(style))
    return t


def _hauteur(elements: list) -> float:
    """Hauteur occupée par des éléments mis l'un sous l'autre (espaces avant / après compris)."""
    return sum(e.wrap(LARGEUR_UTILE, HAUTEUR_UTILE * 10)[1] + e.getSpaceBefore() + e.getSpaceAfter()
               for e in elements)


def _plus_grand(n: int, tient) -> int:
    """Plus grand k (0 <= k <= n) tel que tient(k) ; tient est croissant puis faux (recherche dichotomique)."""
    if tient(n):
        return n
    bas, haut = 0, n
    while haut - bas > 1:
        milieu = (bas + haut) // 2
        if tient(milieu):
            bas = milieu
        else:
            haut = milieu
    return bas


def _grille(entetes: list[str], lignes: list[list[str]], largeurs: list[float], couleur, st: dict,
            droite: set[int]) -> Table:
    """Tableau compact : une ligne par producteur (textes déjà mis en forme), fond alterné."""
    data = [[Paragraph(_sur(e), st["entete"]) for e in entetes]]
    data += [[Paragraph(v, st["cellule_d"] if k in droite else st["cellule"]) for k, v in enumerate(ligne)]
             for ligne in lignes]
    t = Table(data, colWidths=[w * cm for w in largeurs], repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), couleur), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, FOND]),
        ("LINEBELOW", (0, 0), (-1, -1), 0.3, FILET), ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
    return t


def _lots_livres(g: pd.DataFrame) -> str:
    """Case « lots livrés » d'un producteur : n° de lot, date et volume de chaque lot."""
    return '<font size="6.8">' + ' <font color="#9A9EB5">|</font> '.join(
        f"<b>{_sur(r['N° lot'])}</b> {_date_courte(r['Date de livraison'])} : {_kg(r['Volume livré (kg)'])} kg"
        for _, r in g.iterrows()) + "</font>"


def _section_bornee(tete: list, lignes: list[list[str]], volumes: list[float], construire, st: dict,
                    suite: str, fin: list | None = None) -> list:
    """Section tenant sur une page au plus : si la liste est trop longue, seuls les premiers producteurs (les plus
    importants : la liste est déjà triée) sont gardés, suivis de « … et N autres ». fin : éléments ajoutés après
    le tableau, sur la même page (notes)."""
    fin = fin or []
    note = Paragraph("… et 9 999 autres producteurs (9 999 999 kg) : " + suite, st["note"])
    place = HAUTEUR_UTILE - _hauteur(tete) - _hauteur(fin) - 8
    if _hauteur([construire(lignes)]) <= place:        # tout tient : rien n'est coupé
        k = len(lignes)
    else:                                               # sinon, garder la place de la mention « … et N autres »
        budget = place - _hauteur([Spacer(1, 3), note])
        k = _plus_grand(len(lignes), lambda k: _hauteur([construire(lignes[:k])]) <= budget)
    elements = tete + [construire(lignes[:k])]
    if k < len(lignes):
        reste = len(lignes) - k
        elements += [Spacer(1, 3), Paragraph(
            f"<b>… et {_kg(reste)} autre{'s' if reste > 1 else ''} producteur{'s' if reste > 1 else ''} "
            f"({_kg(sum(volumes[k:]))} kg)</b> : {suite}", st["note"])]
    return [KeepTogether(elements + fin)]


def _tete(titre: str, couleur, n: int, explication: str, st: dict) -> list:
    return [Paragraph(f'<font color="#{couleur.hexval()[2:]}">{_sur(titre)}</font> '
                      f"({_kg(n)} producteur{'s' if n > 1 else ''})", st["h2"]),
            Paragraph(_sur(explication), st["note"]), Spacer(1, 4)]


def _section_registre(titre: str, explication: str, df: pd.DataFrame, extra: str, couleur, st: dict,
                      fin: list | None = None) -> list:
    groupes = [g for _, g in df.groupby("Code planteur", sort=False)] if len(df) else []
    tete = _tete(titre, couleur, len(groupes), explication, st)
    if not groupes:
        return [KeepTogether(tete + [Paragraph("Aucun producteur.", st["texte"])] + (fin or []))]
    lignes, volumes = [], []
    for g in groupes:
        r = g.iloc[0]
        lignes.append([f"<b>{_sur(r['Code planteur'])}</b>", _sur(r["Nom"]), _sur(r["Section"]),
                       _kg(r["Estimation (kg)"]), _kg(r["Livré total (kg)"]), _pct(r["% LIV"]), _kg(r[extra]),
                       _lots_livres(g)])
        volumes.append(float(r["Livré total (kg)"]))
    entetes = ["Code planteur", "Nom", "Section", "Estimation (kg)", "Livré total (kg)", "% LIV", extra,
               "Lots livrés : n° de lot, date de livraison (jj/mm/aa), volume"]
    largeurs = [2.2, 3.6, 2.0, 1.8, 1.8, 1.5, 1.8, 11.7]
    return _section_bornee(tete, lignes, volumes,
                           lambda l: _grille(entetes, l, largeurs, couleur, st, droite={3, 4, 5, 6}), st,
                           "liste complète dans la feuille SUIVI TRACA (Excel), colonne OBSERVATION.", fin)


def _section_hors(rap: Rapport, st: dict, fin: list | None = None) -> list:
    df = rap.hors_registre
    groupes = [g for _, g in df.groupby("Code planteur livré", sort=False)] if len(df) else []
    tete = _tete("Producteurs hors registre", VIOLET, len(groupes),
                 "Producteurs présents dans les livraisons mais absents du registre chargé, les plus gros volumes "
                 "d'abord. Le code suggéré est un code du registre qui pourrait correspondre (plantation livrée ou "
                 "code très proche) : il reste à vérifier.", st)
    if not rap.registre_charge:
        return [KeepTogether(tete + [Paragraph("Registre non chargé : contrôle impossible.", st["texte"])]
                             + (fin or []))]
    if not groupes:
        return [KeepTogether(tete + [Paragraph("Aucun producteur hors registre.", st["texte"])] + (fin or []))]
    lignes, volumes = [], []
    for g in groupes:
        r = g.iloc[0]
        lignes.append([f"<b>{_sur(r['Code planteur livré'])}</b>", _sur(r["Code(s) plantation"]),
                       _kg(r["Livré total (kg)"]), _sur(r["Code registre suggéré"]), _lots_livres(g)])
        volumes.append(float(r["Livré total (kg)"]))
    entetes = ["Code planteur livré", "Code(s) plantation", "Livré total (kg)", "Code registre suggéré",
               "Lots livrés : n° de lot, date de livraison (jj/mm/aa), volume"]
    largeurs = [2.6, 4.4, 2.0, 2.6, 14.8]
    return _section_bornee(tete, lignes, volumes,
                           lambda l: _grille(entetes, l, largeurs, VIOLET, st, droite={2}), st,
                           "liste complète dans la page Contrôle registre.", fin)


def _section_lots(rap: Rapport, st: dict, place_page_1: float) -> list:
    """Synthèse par lot : sur la fin de la page 1 et, au besoin, la page 2 ; jamais au-delà."""
    df = rap.lots
    n = df["N° lot"].nunique() if len(df) else 0
    tete = [Paragraph(f"Synthèse par lot ({_kg(n)} lot{'s' if n > 1 else ''} concerné{'s' if n > 1 else ''})",
                      st["h2"]),
            Paragraph("Pour chaque lot où livre au moins un producteur signalé : une ligne par type d'observation, "
                      "avec les producteurs, le volume et les sacs concernés, à côté du volume et des sacs de tout "
                      "le lot. Date du lot : première livraison du lot.", st["note"]), Spacer(1, 4)]
    if df.empty:
        return [KeepTogether(tete + [Paragraph("Aucun lot concerné.", st["texte"])])]
    teintes = {OBS_DEPASSEMENT: f"#{ROUGE.hexval()[2:]}", OBS_ALERTE: f"#{ORANGE.hexval()[2:]}",
               OBS_HORS: f"#{VIOLET.hexval()[2:]}"}

    def construire(k: int) -> Table:
        return _tableau(df.iloc[:k], COLS_LOTS, [4.4, 2.4, 4.6, 2.2, 3.0, 2.6, 3.4, 2.6], PRINCIPALE, st,
                        groupe="N° lot",
                        nombres={"Producteurs", "Volume concerné (kg)", "Nb sacs concernés",
                                 "Volume total du lot (kg)", "Nb sacs du lot"},
                        pourcents=set(), dates={"Date du lot"},
                        repetees={"N° lot", "Date du lot", "Volume total du lot (kg)", "Nb sacs du lot"},
                        teintes=teintes)

    # place : fin de la page 1 + page 2 entière, moins l'en-tête répété en page 2 et une marge de coupure
    note = Paragraph("… et 999 autres lignes (lots suivants) : synthèse complète dans la feuille SUIVI TRACA.",
                     st["note"])
    budget = place_page_1 + HAUTEUR_UTILE - _hauteur(tete) - _hauteur([note]) - 60
    k = _plus_grand(len(df), lambda k: _hauteur([construire(k)]) <= budget)
    elements = tete + [construire(k)]
    if k < len(df):
        elements += [Spacer(1, 3), Paragraph(
            f"<b>… et {_kg(len(df) - k)} autres lignes (lots suivants)</b> : voir la feuille SUIVI TRACA (Excel).",
            st["note"])]
    return elements


def _elements(rap: Rapport, sources: list[tuple[str, str]], st: dict) -> list:
    """Plan (5 pages au plus) : pages 1-2 synthèse et synthèse par lot ; puis dépassement, alerte et hors
    registre, chacun sur une page au plus (plusieurs sur une même page quand ils tiennent)."""
    seuil = _pct(SEUIL).replace(",0", "")
    debut = [Paragraph("Rapport de suivi de traçabilité", st["titre"]), Paragraph(_sur(rap.titre), st["sous_titre"])]
    for libelle, fichier in sources:
        if fichier:
            debut.append(Paragraph(f"<b>{_sur(libelle)} :</b> {_sur(fichier)}", st["note"]))
    debut += [Spacer(1, 8), Paragraph("Synthèse", st["h2"]), _synthese(rap, st)]
    elements = debut + _section_lots(rap, st, max(0.0, HAUTEUR_UTILE - _hauteur(debut)))
    elements += _section_registre(
        "Producteurs en dépassement : plus de 100 % de l'estimation", "Producteurs du registre qui ont livré plus "
        "que leur estimation, du plus fort % LIV au plus faible. Excédent = livré total - estimation.",
        rap.depassement, EXCEDENT, ROUGE, st)
    elements += _section_registre(
        f"Producteurs en alerte : {seuil} à 100 % de l'estimation", f"Producteurs du registre qui ont déjà livré "
        f"au moins {seuil} de leur estimation, sans la dépasser, du plus fort % LIV au plus faible. Reste à livrer "
        "= estimation - livré total.", rap.alerte, RESTE, ORANGE, st)
    notes = [Spacer(1, 8), Paragraph(
        "Date de livraison : première livraison du producteur dans le lot. Estimation : estimation du registre "
        "(surface × rendement moyen quand elle est absente). % LIV = livré total ÷ estimation.", st["note"])]
    elements += _section_hors(rap, st, fin=notes)
    return elements


def rendre(rap: Rapport, sources: list[tuple[str, str]], genere_le: dt.datetime, compresser: bool = True,
           logo: str | Path | None = None) -> bytes:
    """PDF du rapport. sources : [(libellé, fichier)] affichés sous le titre ; logo : image (PNG) placée en
    haut à droite de la première page, si le fichier existe. Bandeau de pied de page à la couleur principale,
    pagination « page n / N » (le document est mis en page deux fois pour connaître N)."""
    st = _styles()
    pied = _sur(f"Rapport de suivi de traçabilité · généré le {genere_le:%d/%m/%Y à %H:%M}").replace("&amp;", "&")
    total = {"pages": 0}

    def _page(canvas, doc):
        canvas.saveState()
        largeur = doc.pagesize[0]
        canvas.setFillColor(PRINCIPALE)
        canvas.rect(0, 0, largeur, 1.1 * cm, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica", 8)
        canvas.drawString(doc.leftMargin, 0.42 * cm, pied)
        numero = f"page {doc.page} / {total['pages']}" if total["pages"] else f"page {doc.page}"
        canvas.drawRightString(largeur - doc.rightMargin, 0.42 * cm, numero)
        canvas.restoreState()

    def _premiere_page(canvas, doc):
        if logo is not None and Path(logo).is_file():
            largeur = 5.2 * cm
            img = ImageReader(str(logo))
            w, h = img.getSize()
            hauteur = largeur * h / w
            canvas.drawImage(img, doc.pagesize[0] - doc.rightMargin - largeur,
                             doc.pagesize[1] - 0.9 * cm - hauteur, largeur, hauteur, mask="auto")
        _page(canvas, doc)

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
