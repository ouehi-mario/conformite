"""Suppression de lignes dans un classeur Excel, au niveau du XML : seules les feuilles concernées sont
réécrites (lignes retirées, lignes suivantes renumérotées) ; toutes les autres parties du fichier
(autres onglets, styles, textes partagés, extensions…) sont recopiées octet pour octet.

Dans une feuille modifiée, comme quand on supprime des lignes dans Excel :
- les formules partagées sont écrites en entier dans chaque cellule ;
- chaque référence d'une formule (relative ou absolue, de cette feuille ou d'une autre feuille dont on
  retire aussi des lignes) est recalée sur la nouvelle position de sa ligne ; une plage est réduite des
  lignes retirées ; une référence vers une ligne retirée devient #REF! ;
- dimension, filtre automatique, cellules fusionnées, liens, validations et mises en forme
  conditionnelles (plages et formules) sont recalés ; une validation qui ne porte plus sur aucune
  ligne est retirée ;
- les noms définis du classeur (zone du filtre, zone d'impression…) sont recalés ;
- la chaîne de calcul (calcChain) est retirée : Excel la reconstruit à l'ouverture.
Un onglet qui contient un tableau Excel (Insertion > Tableau) est refusé : sa plage ne serait pas recalée."""

from __future__ import annotations

import bisect
import html
import io
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from xml.sax.saxutils import escape

from openpyxl.formula.tokenizer import Token, Tokenizer
from openpyxl.formula.translate import Translator
from openpyxl.utils import column_index_from_string, get_column_letter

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

    def ancienne(self, nouvelle: int) -> int:
        """Ligne d'origine de la ligne gardée qui porte maintenant le numéro `nouvelle`."""
        r = nouvelle
        while self.ligne(r) != nouvelle:
            r += 1
        return r

    def sqref(self, sqref: str) -> str | None:
        morceaux = [p for p in (self.plage(r) for r in sqref.split()) if p]
        return " ".join(morceaux) or None


def _deplacer(formule: str, origine: str, cible: str) -> str:
    """Formule (sans « = ») écrite pour la cellule `origine`, recopiée en `cible` (comme un copier-coller :
    sert à écrire une formule partagée dans chacune de ses cellules)."""
    if origine == cible:
        return formule
    return Translator("=" + formule, origin=origine).translate_formula(cible)[1:]


_FEUILLE_REF = re.compile(r"^((?:'(?:[^']|'')+'|[^!']+)!)?(.+)$")
_LIGNES = re.compile(r"^(\$?)(\d+):(\$?)(\d+)$")


def _nom_feuille(prefixe: str) -> str:
    nom = prefixe[:-1]
    return nom[1:-1].replace("''", "'") if nom.startswith("'") else nom


def _recaler_reference(texte: str, feuille: str, renums: dict[str, "_Renumerotation"]) -> str:
    """Référence (A1, $A$1, A1:B5, 3:7, Feuille!A1…) après suppression de lignes ; #REF! si elle disparaît."""
    m = _FEUILLE_REF.match(texte)
    prefixe, corps = m.group(1) or "", m.group(2)
    renum = renums.get(_nom_feuille(prefixe) if prefixe else feuille)
    if renum is None:
        return texte
    lignes = _LIGNES.match(corps)
    if lignes:
        d = int(lignes.group(2)) - renum.avant(int(lignes.group(2)))
        f = int(lignes.group(4)) - renum.avant(int(lignes.group(4)), inclus=True)
        return f"{prefixe}{lignes.group(1)}{d}:{lignes.group(3)}{f}" if f >= d else f"{prefixe}#REF!"
    if not (_CELLULE.match(corps) or (":" in corps and all(_CELLULE.match(x) for x in corps.split(":")))):
        return texte  # nom défini, colonnes entières (A:A)… : inchangé
    nouveau = renum.plage(corps)
    return f"{prefixe}{nouveau}" if nouveau else f"{prefixe}#REF!"


def _recaler(formule: str, feuille: str, renums: dict[str, "_Renumerotation"]) -> str:
    """Formule (sans « = ») dont les références sont recalées après suppression de lignes."""
    tok = Tokenizer("=" + formule)
    for t in tok.items:
        if t.type == Token.OPERAND and t.subtype == Token.RANGE:
            t.value = _recaler_reference(t.value, feuille, renums)
    return tok.render()[1:]


_CELLULE_XML = re.compile(r'<c r="([A-Z]+\d+)"(?:[^>]*/>|[^>]*>.*?</c>)', flags=re.S)
_FORMULE_XML = re.compile(r"<f(\s[^>]*)?(?:/>|>(.*?)</f>)", flags=re.S)


def _cellules_partagees(xml: str) -> dict[str, tuple[str, str]]:
    """{si: (texte de la formule, cellule maître)} pour les formules partagées. Chaque cellule est lue
    séparément ; l'ordre des attributs de <f> n'importe pas."""
    maitres = {}
    for c in _CELLULE_XML.finditer(xml):
        f = _FORMULE_XML.search(c.group(0))
        if not f or f.group(2) is None:
            continue
        attrs = f.group(1) or ""
        si = re.search(r'\ssi="(\d+)"', attrs)
        if re.search(r'\st="shared"', attrs) and si and re.search(r"\sref=", attrs):
            maitres[si.group(1)] = (html.unescape(f.group(2)), c.group(1))
    return maitres


def _feuille_sans_lignes(xml: str, retirees: set[int], feuille: str = "",
                         renums: dict[str, _Renumerotation] | None = None) -> str:
    """feuille : nom de l'onglet ; renums : renumérotation de chaque onglet modifié (références croisées)."""
    renum = _Renumerotation(retirees)
    renums = {**(renums or {}), feuille: renum}
    maitres = _cellules_partagees(xml)

    def _cellule(m: re.Match) -> str:
        c = m.group(0)
        ancienne = re.match(r'<c r="([A-Z]+)(\d+)"', c)
        col, lig = ancienne.group(1), int(ancienne.group(2))
        nouvelle = f"{col}{renum.ligne(lig)}"
        c = c.replace(f'r="{col}{lig}"', f'r="{nouvelle}"', 1)
        f = _FORMULE_XML.search(c)
        if f:
            attrs = f.group(1) or ""
            if re.search(r'\st="shared"', attrs):
                si = re.search(r'\ssi="(\d+)"', attrs).group(1)
                texte, maitre = maitres[si]
                formule = _recaler(_deplacer(texte, maitre, f"{col}{lig}"), feuille, renums)
                c = c.replace(f.group(0), f"<f>{escape(formule)}</f>", 1)
            elif not re.search(r"\st=", attrs) and f.group(2) is not None:  # formule simple (matricielles non touchées)
                formule = _recaler(html.unescape(f.group(2)), feuille, renums)
                c = c.replace(f.group(0), f"<f{attrs}>{escape(formule)}</f>", 1)
        return c

    def _ligne(m: re.Match) -> str:
        n = int(m.group(1))
        nouvelle = renum.ligne(n)
        if nouvelle is None:
            return ""
        row = re.sub(r'^<row r="\d+"', f'<row r="{nouvelle}"', m.group(0))
        return _CELLULE_XML.sub(_cellule, row)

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
    def _validation(m: re.Match) -> str:
        bloc = m.group(0)
        ancien = re.search(r'\ssqref="([^"]*)"', bloc)
        if not ancien:
            return bloc
        nouveau = renum.sqref(ancien.group(1))
        return "" if nouveau is None else bloc.replace(f'sqref="{ancien.group(1)}"', f'sqref="{nouveau}"', 1)

    queue = re.sub(r"<dataValidation [^>]*?(?:/>|>.*?</dataValidation>)", _validation, queue, flags=re.S)
    queue = re.sub(r'<dataValidations([^>]*?)count="\d+"([^>]*)>(.*?)</dataValidations>',
                   lambda m: (f'<dataValidations{m.group(1)}count="{m.group(3).count("<dataValidation ")}"'
                              f'{m.group(2)}>{m.group(3)}</dataValidations>') if "<dataValidation " in m.group(3) else "",
                   queue, flags=re.S)

    def _coin(sqref: str) -> tuple[int, int] | None:
        """(colonne, ligne) du coin haut-gauche de l'ensemble des plages (référence des formules de MFC)."""
        coins = []
        for r in sqref.split():
            for x in r.split(":"):
                c = _CELLULE.match(x)
                if c:
                    coins.append((column_index_from_string(c.group(2)), int(c.group(4))))
        return (min(c for c, _ in coins), min(l for _, l in coins)) if coins else None

    def _mfc(m: re.Match) -> str:
        bloc = m.group(0)
        ancien = re.search(r'sqref="([^"]*)"', bloc).group(1)
        nouveau = renum.sqref(ancien)
        if nouveau is None:
            return ""
        bloc = bloc.replace(f'sqref="{ancien}"', f'sqref="{nouveau}"', 1)
        coin, coin_nouveau = _coin(ancien), _coin(nouveau)
        if coin and coin_nouveau:
            # formule écrite pour l'ancien coin : recopiée sur la ligne d'origine du nouveau coin, puis recalée
            o = f"{get_column_letter(coin[0])}{coin[1]}"
            d = f"{get_column_letter(coin[0])}{renum.ancienne(coin_nouveau[1])}"
            bloc = re.sub(r"<formula>(.*?)</formula>", lambda f: "<formula>" + escape(
                _recaler(_deplacer(html.unescape(f.group(1)), o, d), feuille, renums)) + "</formula>",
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

    renums = {t: _Renumerotation(l) for t, l in lignes.items()}
    feuilles = {t: zin.read(chemins[t]).decode("utf-8") for t in lignes}
    avec_tableau = [t for t, x in feuilles.items() if "<tablePart" in x]
    if avec_tableau:  # la plage d'un tableau Excel (tables/*.xml) n'est pas recalée : on refuse plutôt qu'abîmer
        raise ValueError("Suppression de lignes impossible : l'onglet " + ", ".join(f"« {t} »" for t in avec_tableau)
                         + " contient un tableau Excel (Insertion > Tableau). Convertissez-le en plage puis recommencez.")
    remplaces = {chemins[t]: _feuille_sans_lignes(x, lignes[t], t, renums).encode("utf-8") for t, x in feuilles.items()}
    # noms définis (zone du filtre _FilterDatabase, zone d'impression…) qui visent les onglets modifiés
    wb_nouveau = re.sub(r"(<definedName [^>]*>)(.*?)(</definedName>)",
                        lambda m: m.group(1) + escape(_recaler(html.unescape(m.group(2)), "", renums)) + m.group(3),
                        wb_xml, flags=re.S)
    if wb_nouveau != wb_xml:
        remplaces["xl/workbook.xml"] = wb_nouveau.encode("utf-8")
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

