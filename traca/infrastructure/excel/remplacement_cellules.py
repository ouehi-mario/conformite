"""Remplacement de valeurs de cellules, au niveau du XML : seules les feuilles concernées sont réécrites,
et dans ces feuilles seules les cellules visées changent (leur style est gardé). Le reste du classeur
est recopié octet pour octet. Si une cellule remplacée contenait une formule, la chaîne de calcul
(calcChain) est retirée : Excel la reconstruit à l'ouverture."""

from __future__ import annotations

import io
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile

from openpyxl.utils import column_index_from_string

from traca.infrastructure.excel.ajout_colonnes import cellule_xml

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
       "p": "http://schemas.openxmlformats.org/package/2006/relationships"}

_CELLULE = re.compile(r'<c r="([A-Z]+)(\d+)"((?:\s[^>]*?)?)(?:/>|>(.*?)</c>)', flags=re.S)


def _feuille(xml: str, valeurs: dict[str, object]) -> tuple[str, bool]:
    """valeurs : {« G5 »: valeur}. Renvoie (xml, une formule a été remplacée)."""
    par_ligne: dict[int, dict[str, object]] = {}
    for ref, v in valeurs.items():
        m = re.match(r"([A-Z]+)(\d+)$", ref)
        par_ligne.setdefault(int(m.group(2)), {})[m.group(1)] = v
    formule = False

    def _ligne(m: re.Match) -> str:
        n = int(m.group(1))
        cibles = par_ligne.get(n)
        if not cibles:
            return m.group(0)
        row = m.group(0)
        if row.endswith("/>"):
            row = row[:-2] + "></row>"
        restantes = dict(cibles)

        def _c(c: re.Match) -> str:
            nonlocal formule
            col = c.group(1)
            if col not in restantes:
                return c.group(0)
            style = re.search(r'\ss="(\d+)"', c.group(3) or "")
            formule = formule or "<f" in (c.group(4) or "")
            return cellule_xml(f"{col}{n}", restantes.pop(col), style.group(1) if style else "")

        row = _CELLULE.sub(_c, row)
        for col, v in sorted(restantes.items(), key=lambda kv: column_index_from_string(kv[0])):
            nouvelle = cellule_xml(f"{col}{n}", v)
            idx = column_index_from_string(col)
            # insérée avant la première cellule de colonne plus grande (l'ordre des colonnes est obligatoire)
            for c in _CELLULE.finditer(row):
                if column_index_from_string(c.group(1)) > idx:
                    row = row[:c.start()] + nouvelle + row[c.start():]
                    break
            else:
                row = row[: -len("</row>")] + nouvelle + "</row>"
        return row

    debut, fin = xml.index("<sheetData"), xml.index("</sheetData>")
    donnees = re.sub(r'<row r="(\d+)"(?:[^>]*/>|[^>]*>.*?</row>)', _ligne, xml[debut:fin], flags=re.S)
    return xml[:debut] + donnees + xml[fin:], formule


def remplacer_cellules(data: bytes, remplacements: dict[str, dict[str, object]]) -> bytes:
    """Copie du classeur avec les valeurs remplacées : {nom exact de l'onglet: {« G5 »: valeur}}."""
    remplacements = {t: v for t, v in remplacements.items() if v}
    if not remplacements:
        return data
    zin = zipfile.ZipFile(io.BytesIO(data))
    rels = {r.get("Id"): r.get("Target") for r in
            ET.fromstring(zin.read("xl/_rels/workbook.xml.rels")).findall("p:Relationship", _NS)}
    chemins = {}
    for e in ET.fromstring(zin.read("xl/workbook.xml")).find("m:sheets", _NS):
        cible = rels[e.get("{%s}id" % _NS["r"])]
        chemins[e.get("name")] = cible.lstrip("/") if cible.startswith("/") else posixpath.normpath(
            posixpath.join("xl", cible))
    inconnus = set(remplacements) - set(chemins)
    if inconnus:
        raise ValueError("Onglet(s) introuvable(s) : " + ", ".join(sorted(inconnus)))

    remplaces, formule = {}, False
    for t, v in remplacements.items():
        xml, f = _feuille(zin.read(chemins[t]).decode("utf-8"), v)
        remplaces[chemins[t]] = xml.encode("utf-8")
        formule = formule or f
    retires = set()
    if formule and "xl/calcChain.xml" in zin.namelist():
        retires.add("xl/calcChain.xml")
        remplaces["xl/_rels/workbook.xml.rels"] = re.sub(
            r"<Relationship [^>]*calcChain[^>]*/>", "", zin.read("xl/_rels/workbook.xml.rels").decode("utf-8")).encode()
        remplaces["[Content_Types].xml"] = re.sub(
            r'<Override [^>]*PartName="/xl/calcChain.xml"[^>]*/>', "",
            zin.read("[Content_Types].xml").decode("utf-8")).encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            if info.filename not in retires:
                zout.writestr(info, remplaces.get(info.filename, zin.read(info.filename)))
    return out.getvalue()
