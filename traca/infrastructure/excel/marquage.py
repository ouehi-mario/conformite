"""Marquer un classeur Excel au niveau du XML, sans réécrire le reste du fichier :
- surligner des cellules (fond orange ajouté à leur style : police, format et bordures gardés) ;
- ajouter un onglet de texte et de nombres (ex. « Modifications ») à la fin du classeur.
Les autres parties du fichier sont recopiées octet pour octet."""

from __future__ import annotations

import io
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from xml.sax.saxutils import escape

from openpyxl.utils import get_column_letter

from traca.infrastructure.excel.ajout_colonnes import cellule_xml

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
       "p": "http://schemas.openxmlformats.org/package/2006/relationships"}
COULEUR = "FFFFC000"   # orange Excel : distinct du jaune souvent déjà utilisé dans les registres


def _chemins(zin: zipfile.ZipFile) -> dict[str, str]:
    rels = {r.get("Id"): r.get("Target") for r in
            ET.fromstring(zin.read("xl/_rels/workbook.xml.rels")).findall("p:Relationship", _NS)}
    out = {}
    for e in ET.fromstring(zin.read("xl/workbook.xml")).find("m:sheets", _NS):
        cible = rels[e.get("{%s}id" % _NS["r"])]
        out[e.get("name")] = cible.lstrip("/") if cible.startswith("/") else posixpath.normpath(
            posixpath.join("xl", cible))
    return out


def _ajouter(styles: str, balise: str, element: str) -> tuple[str, int]:
    """Ajoute `element` à la liste <balise count=…> de styles.xml ; renvoie (styles, index du nouvel élément)."""
    m = re.search(rf"<{balise}(\s[^>]*)?>(.*?)</{balise}>", styles, flags=re.S)
    if m is None:  # liste vide <balise/> ou absente
        vide = re.search(rf"<{balise}(\s[^>]*)?/>", styles)
        if vide is None:
            raise ValueError(f"styles.xml sans <{balise}>")
        return styles[:vide.start()] + f'<{balise} count="1">{element}</{balise}>' + styles[vide.end():], 0
    enfant = {"fills": "fill", "fonts": "font", "cellXfs": "xf"}[balise]
    n = len(re.findall(rf"<{enfant}[\s>/]", m.group(2)))
    attrs = re.sub(r'\scount="\d+"', "", m.group(1) or "")
    bloc = f'<{balise} count="{n + 1}"{attrs}>{m.group(2)}{element}</{balise}>'
    return styles[:m.start()] + bloc + styles[m.end():], n


def _xfs(styles: str) -> list[str]:
    m = re.search(r"<cellXfs[^>]*>(.*?)</cellXfs>", styles, flags=re.S)
    return re.findall(r"<xf\b[^>]*?(?:/>|>.*?</xf>)", m.group(1), flags=re.S) if m else []


def _avec_fond(xf: str, fill: int) -> str:
    """Copie d'un style de cellule avec le fond `fill`."""
    tete = re.match(r"<xf\b[^>]*?(?=/?>)", xf).group(0)
    tete = re.sub(r'\s(fillId|applyFill)="[^"]*"', "", tete)
    return f'{tete} fillId="{fill}" applyFill="1"' + xf[len(re.match(r"<xf\b[^>]*?(?=/?>)", xf).group(0)):]


def surligner(data: bytes, cellules: dict[str, set[str]]) -> bytes:
    """Copie du classeur avec un fond orange sur les cellules {nom exact de l'onglet: {« A5 », …}}."""
    cellules = {t: set(c) for t, c in cellules.items() if c}
    if not cellules:
        return data
    zin = zipfile.ZipFile(io.BytesIO(data))
    chemins = _chemins(zin)
    inconnus = set(cellules) - set(chemins)
    if inconnus:
        raise ValueError("Onglet(s) introuvable(s) : " + ", ".join(sorted(inconnus)))
    styles = zin.read("xl/styles.xml").decode("utf-8")
    styles, fill = _ajouter(styles, "fills",
                            f'<fill><patternFill patternType="solid"><fgColor rgb="{COULEUR}"/>'
                            '<bgColor indexed="64"/></patternFill></fill>')
    xfs = _xfs(styles)
    if not xfs:
        styles, _ = _ajouter(styles, "cellXfs", '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>')
        xfs = _xfs(styles)
    surlignes: dict[int, int] = {}   # style d'origine → style surligné

    def _surligne(s: int) -> int:
        nonlocal styles
        if s not in surlignes:
            styles, surlignes[s] = _ajouter(styles, "cellXfs", _avec_fond(xfs[s if s < len(xfs) else 0], fill))
        return surlignes[s]

    remplaces = {}
    for t, refs in cellules.items():
        xml = zin.read(chemins[t]).decode("utf-8")

        def _c(m: re.Match) -> str:
            if m.group(1) not in refs:
                return m.group(0)
            attrs = m.group(2) or ""
            s = re.search(r'\ss="(\d+)"', attrs)
            nouveau = _surligne(int(s.group(1)) if s else 0)
            attrs = re.sub(r'\ss="\d+"', "", attrs) + f' s="{nouveau}"'
            return f'<c r="{m.group(1)}"{attrs}{m.group(3)}'

        xml = re.sub(r'<c r="([A-Z]+\d+)"((?:\s[^>]*?)?)(/>|>)', _c, xml)
        remplaces[chemins[t]] = xml.encode("utf-8")
    remplaces["xl/styles.xml"] = styles.encode("utf-8")
    return _recopier(zin, remplaces)


def ajouter_onglet(data: bytes, nom: str, lignes: list[list], largeurs: list[float] | None = None) -> bytes:
    """Copie du classeur avec un onglet `nom` ajouté à la fin (ligne 1 = en-tête en gras, figée)."""
    zin = zipfile.ZipFile(io.BytesIO(data))
    existants = set(_chemins(zin))
    base, i = nom[:31], 2
    while nom in existants:
        nom = f"{base[:27]} ({i})"
        i += 1
    styles = zin.read("xl/styles.xml").decode("utf-8")
    styles, police = _ajouter(styles, "fonts", '<font><b/><sz val="11"/><name val="Calibri"/></font>')
    styles, gras = _ajouter(styles, "cellXfs",
                            f'<xf numFmtId="0" fontId="{police}" fillId="0" borderId="0" xfId="0" applyFont="1"/>')

    rangs = []
    for r, valeurs in enumerate(lignes, 1):
        cells = "".join(cellule_xml(f"{get_column_letter(c)}{r}", v, str(gras) if r == 1 else "")
                        for c, v in enumerate(valeurs, 1) if v is not None and v == v)
        rangs.append(f'<row r="{r}">{cells}</row>')
    cols = "".join(f'<col min="{c}" max="{c}" width="{w}" customWidth="1"/>' for c, w in enumerate(largeurs or [], 1))
    feuille = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               f'<worksheet xmlns="{_NS["m"]}" xmlns:r="{_NS["r"]}">'
               '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
               'state="frozen"/></sheetView></sheetViews>'
               + (f"<cols>{cols}</cols>" if cols else "")
               + f'<sheetData>{"".join(rangs)}</sheetData></worksheet>')

    noms = set(zin.namelist())
    n = 1
    while f"xl/worksheets/sheet{n}.xml" in noms:
        n += 1
    chemin = f"xl/worksheets/sheet{n}.xml"
    rels = zin.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    ids = {int(x) for x in re.findall(r'Id="rId(\d+)"', rels)}
    rid = f"rId{max(ids, default=0) + 1}"
    rels = rels.replace("</Relationships>", f'<Relationship Id="{rid}" Type="{_NS["r"]}/worksheet" '
                                            f'Target="worksheets/sheet{n}.xml"/></Relationships>')
    wb = zin.read("xl/workbook.xml").decode("utf-8")
    sheet_id = max((int(x) for x in re.findall(r'<sheet\b[^>]*\ssheetId="(\d+)"', wb)), default=0) + 1
    prefixe = re.search(r'xmlns:(\w+)="' + re.escape(_NS["r"]) + '"', wb)
    r_ns = prefixe.group(1) if prefixe else "r"
    if not prefixe:
        wb = re.sub(r"<workbook\b", f'<workbook xmlns:r="{_NS["r"]}"', wb, count=1)
    wb = wb.replace("</sheets>", f'<sheet name="{escape(nom, {chr(34): "&quot;"})}" sheetId="{sheet_id}" '
                                 f'{r_ns}:id="{rid}"/></sheets>')
    types = zin.read("[Content_Types].xml").decode("utf-8")
    types = types.replace("</Types>", f'<Override PartName="/{chemin}" ContentType="application/'
                                      'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
    remplaces = {"xl/styles.xml": styles.encode("utf-8"), "xl/workbook.xml": wb.encode("utf-8"),
                 "xl/_rels/workbook.xml.rels": rels.encode("utf-8"), "[Content_Types].xml": types.encode("utf-8"),
                 chemin: feuille.encode("utf-8")}
    return _recopier(zin, remplaces)


def _recopier(zin: zipfile.ZipFile, remplaces: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            zout.writestr(info, remplaces.pop(info.filename, None) or zin.read(info.filename))
        for nom, contenu in remplaces.items():   # parties nouvelles (onglet ajouté)
            zout.writestr(nom, contenu)
    return out.getvalue()
