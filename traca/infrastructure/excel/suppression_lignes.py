"""Suppression de lignes dans un classeur Excel, au niveau du XML : seules les feuilles concernées sont
réécrites (lignes retirées, lignes suivantes renumérotées) ; toutes les autres parties du fichier
(autres onglets, styles, textes partagés, extensions…) sont recopiées octet pour octet.

Dans une feuille modifiée :
- les formules partagées sont écrites en entier dans chaque cellule, puis déplacées avec leur ligne
  (une référence relative à la même ligne, comme TRIM(A2), suit sa ligne ; les références absolues
  ne bougent pas) ;
- dimension, filtre automatique, cellules fusionnées, liens, validations et mises en forme
  conditionnelles (plages et formules) sont recalés ;
- la chaîne de calcul (calcChain) est retirée : Excel la reconstruit à l'ouverture."""

from __future__ import annotations

import bisect
import html
import io
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from xml.sax.saxutils import escape

from openpyxl.formula.translate import Translator

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
       "p": "http://schemas.openxmlformats.org/package/2006/relationships"}

_CELLULE = re.compile(r"^(\$?)([A-Z]{1,3})(\$?)(\d+)$")


class _Renumerotation:
    """Correspondance ancienne ligne → nouvelle ligne quand des lignes sont retirées."""

    def __init__(self, retirees: set[int]):
        self.retirees = sorted(retirees)
        self._set = set(retirees)

    def avant(self, ligne: int, inclus: bool = False) -> int:
        return (bisect.bisect_right if inclus else bisect.bisect_left)(self.retirees, ligne)

    def ligne(self, ancienne: int) -> int | None:
        """Nouvelle ligne d'une ligne gardée (None si elle est retirée)."""
        return None if ancienne in self._set else ancienne - self.avant(ancienne)

    def plage(self, ref: str) -> str | None:
        """Plage « A1:D10 » ou cellule « K58 » recalée (None si elle disparaît entièrement)."""
        if ":" in ref:
            a, b = ref.split(":")
            ma, mb = _CELLULE.match(a), _CELLULE.match(b)
            if not (ma and mb):  # colonnes entières (A:A), etc. : inchangé
                return ref
            debut = int(ma.group(4)) - self.avant(int(ma.group(4)))
            fin = int(mb.group(4)) - self.avant(int(mb.group(4)), inclus=True)
            if fin < debut:
                return None
            return f"{ma.group(1)}{ma.group(2)}{ma.group(3)}{debut}:{mb.group(1)}{mb.group(2)}{mb.group(3)}{fin}"
        m = _CELLULE.match(ref)
        if not m:
            return ref
        n = self.ligne(int(m.group(4)))
        return None if n is None else f"{m.group(1)}{m.group(2)}{m.group(3)}{n}"

    def sqref(self, sqref: str) -> str | None:
        morceaux = [p for p in (self.plage(r) for r in sqref.split()) if p]
        return " ".join(morceaux) or None


def _deplacer(formule: str, origine: str, cible: str) -> str:
    """Formule (sans « = ») écrite pour la cellule `origine`, déplacée en `cible`."""
    if origine == cible:
        return formule
    return Translator("=" + formule, origin=origine).translate_formula(cible)[1:]


def _cellules_partagees(xml: str) -> dict[str, tuple[str, str]]:
    """{si: (texte de la formule, cellule maître)} pour les formules partagées."""
    maitres = {}
    for m in re.finditer(r'<c r="([A-Z]+\d+)"[^>]*>(?:(?!</c>).)*?<f t="shared" ref="[^"]*" si="(\d+)"[^>]*>(.*?)</f>',
                         xml, flags=re.S):
        maitres[m.group(2)] = (html.unescape(m.group(3)), m.group(1))
    return maitres


def _feuille_sans_lignes(xml: str, retirees: set[int]) -> str:
    renum = _Renumerotation(retirees)
    maitres = _cellules_partagees(xml)

    def _cellule(m: re.Match) -> str:
        c = m.group(0)
        ancienne = re.match(r'<c r="([A-Z]+)(\d+)"', c)
        col, lig = ancienne.group(1), int(ancienne.group(2))
        nouvelle = f"{col}{renum.ligne(lig)}"
        c = c.replace(f'r="{col}{lig}"', f'r="{nouvelle}"', 1)
        f = re.search(r"<f(\s[^>]*)?(?:/>|>(.*?)</f>)", c, flags=re.S)
        if f:
            attrs = f.group(1) or ""
            if 't="shared"' in attrs:
                si = re.search(r'si="(\d+)"', attrs).group(1)
                texte, maitre = maitres[si]
                formule = _deplacer(_deplacer(texte, maitre, f"{col}{lig}"), f"{col}{lig}", nouvelle)
                c = c.replace(f.group(0), f"<f>{escape(formule)}</f>", 1)
            elif "t=" not in attrs and f.group(2) is not None:  # formule simple (les matricielles ne sont pas touchées)
                formule = _deplacer(html.unescape(f.group(2)), f"{col}{lig}", nouvelle)
                c = c.replace(f.group(0), f"<f{attrs}>{escape(formule)}</f>", 1)
        return c

    def _ligne(m: re.Match) -> str:
        n = int(m.group(1))
        nouvelle = renum.ligne(n)
        if nouvelle is None:
            return ""
        row = re.sub(r'^<row r="\d+"', f'<row r="{nouvelle}"', m.group(0))
        return re.sub(r"<c r=\"[A-Z]+\d+\"(?:[^>]*/>|[^>]*>.*?</c>)", _cellule, row, flags=re.S)

    debut, fin = xml.index("<sheetData"), xml.index("</sheetData>")
    donnees = re.sub(r'<row r="(\d+)"(?:[^>]*/>|[^>]*>.*?</row>)', _ligne, xml[debut:fin], flags=re.S)
    tete, queue = xml[:debut], xml[fin:]

    def _attribut(nom: str, texte: str, sqref: bool = False) -> str:
        def _r(m: re.Match) -> str:
            v = renum.sqref(m.group(2)) if sqref else renum.plage(m.group(2))
            return f'{m.group(1)}="{v}"' if v else m.group(0)
        return re.sub(rf'(\s{nom})="([^"]*)"', _r, texte)

    tete = _attribut("ref", tete)  # <dimension ref=…>
    queue = re.sub(r"<autoFilter [^>]*>", lambda m: _attribut("ref", m.group(0)), queue)
    def _avec_ref(m: re.Match) -> str:  # fusion ou lien : retiré si sa plage disparaît
        ref = re.search(r'\sref="([^"]*)"', m.group(0)).group(1)
        nouveau = renum.plage(ref)
        return "" if nouveau is None else m.group(0).replace(f'ref="{ref}"', f'ref="{nouveau}"', 1)

    queue = re.sub(r"<(?:mergeCell|hyperlink) [^>]*/>", _avec_ref, queue)
    queue = re.sub(r"<dataValidation [^>]*>", lambda m: _attribut("sqref", m.group(0), sqref=True), queue)

    def _mfc(m: re.Match) -> str:
        bloc = m.group(0)
        ancien = re.search(r'sqref="([^"]*)"', bloc).group(1)
        nouveau = renum.sqref(ancien)
        if nouveau is None:
            return ""
        # formules relatives à la première cellule de la plage : déplacées comme elle
        o, n = ancien.split()[0].split(":")[0], nouveau.split()[0].split(":")[0]
        bloc = bloc.replace(f'sqref="{ancien}"', f'sqref="{nouveau}"', 1)
        if _CELLULE.match(o) and _CELLULE.match(n) and o != n:
            bloc = re.sub(r"<formula>(.*?)</formula>", lambda f: "<formula>" + escape(
                _deplacer(html.unescape(f.group(1)), o.replace("$", ""), n.replace("$", ""))) + "</formula>",
                bloc, flags=re.S)
        return bloc

    queue = re.sub(r"<conditionalFormatting [^>]*>.*?</conditionalFormatting>", _mfc, queue, flags=re.S)
    queue = re.sub(r"<mergeCells count=\"\d+\">(.*?)</mergeCells>",
                   lambda m: f'<mergeCells count="{m.group(1).count("<mergeCell ")}">{m.group(1)}</mergeCells>'
                   if "<mergeCell " in m.group(1) else "", queue, flags=re.S)
    return tete + donnees + queue


def supprimer_lignes(data: bytes, lignes: dict[str, set[int]]) -> bytes:
    """Copie du classeur sans les lignes indiquées : {nom exact de l'onglet: numéros de ligne Excel}."""
    lignes = {t: set(l) for t, l in lignes.items() if l}
    if not lignes:
        return data
    zin = zipfile.ZipFile(io.BytesIO(data))
    wb_xml = zin.read("xl/workbook.xml").decode("utf-8")
    rels = {r.get("Id"): r.get("Target") for r in
            ET.fromstring(zin.read("xl/_rels/workbook.xml.rels")).findall("p:Relationship", _NS)}
    chemins = {}
    for e in ET.fromstring(wb_xml).find("m:sheets", _NS):
        cible = rels[e.get("{%s}id" % _NS["r"])]
        chemins[e.get("name")] = cible.lstrip("/") if cible.startswith("/") else posixpath.normpath(
            posixpath.join("xl", cible))
    inconnus = set(lignes) - set(chemins)
    if inconnus:
        raise ValueError("Onglet(s) introuvable(s) : " + ", ".join(sorted(inconnus)))

    remplaces = {chemins[t]: _feuille_sans_lignes(zin.read(chemins[t]).decode("utf-8"), l).encode("utf-8")
                 for t, l in lignes.items()}
    retires = set()
    if "xl/calcChain.xml" in zin.namelist():
        retires.add("xl/calcChain.xml")
        remplaces["xl/_rels/workbook.xml.rels"] = re.sub(
            r"<Relationship [^>]*calcChain[^>]*/>", "", zin.read("xl/_rels/workbook.xml.rels").decode("utf-8")).encode("utf-8")
        remplaces["[Content_Types].xml"] = re.sub(
            r'<Override [^>]*PartName="/xl/calcChain.xml"[^>]*/>', "",
            zin.read("[Content_Types].xml").decode("utf-8")).encode("utf-8")

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            if info.filename in retires:
                continue
            zout.writestr(info, remplaces.get(info.filename, zin.read(info.filename)))
    return out.getvalue()

