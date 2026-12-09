"""Feuilles Excel restituées sans modification (registres GMR, Fairtrade…).

Une feuille est lue telle qu'Excel l'affiche : en-têtes d'origine, toutes les colonnes ayant un
en-tête ou une valeur, valeurs non retouchées (texte, espaces, « Non disponible », résultat des
formules). L'index du tableau est le numéro de ligne dans Excel."""

from __future__ import annotations

import io
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field

import openpyxl
import pandas as pd
from openpyxl.utils import get_column_letter


@dataclass
class FeuilleOrigine:
    titre: str             # nom exact de l'onglet
    ligne_entete: int      # numéro de la ligne d'en-tête dans Excel
    tableau: pd.DataFrame  # lignes sous l'en-tête ; index = numéro de ligne Excel
    au_dessus: pd.DataFrame = field(default_factory=pd.DataFrame)  # lignes au-dessus de l'en-tête, mêmes colonnes
    groupes: dict = field(default_factory=dict)  # titres de la ligne juste au-dessus : {colonne: titre}


def ligne_entete_probable(lignes: list[tuple], max_lignes: int = 10) -> int:
    """Numéro (1 = première ligne) de la ligne d'en-tête : parmi les premières lignes, celle qui a le
    plus de cellules de texte (une ligne de titres de groupe ou de numéros de colonnes en a moins)."""
    scores = [sum(isinstance(v, str) and v.strip() != "" for v in r) for r in lignes[:max_lignes]]
    if not scores or max(scores) == 0:
        return 1
    return scores.index(max(scores)) + 1


def lire_feuille(ws, ligne_entete: int | None = None) -> FeuilleOrigine:
    """Feuille complète, sans modification. ligne_entete : numéro Excel (détecté si None)."""
    lignes = list(ws.iter_rows(values_only=True))
    if ligne_entete is None:
        ligne_entete = ligne_entete_probable(lignes)
    i_ent = ligne_entete - 1
    entete = lignes[i_ent] if i_ent < len(lignes) else ()
    donnees = lignes[i_ent + 1:]
    while donnees and all(v is None for v in donnees[-1]):  # lignes vides en fin de feuille
        donnees.pop()
    largeur = max([i + 1 for i, h in enumerate(entete) if h is not None]
                  + [i + 1 for r in lignes[:i_ent] + donnees for i, v in enumerate(r) if v is not None] + [0])
    noms, vus = [], set()
    for i in range(largeur):
        h = entete[i] if i < len(entete) else None
        nom = str(h) if h is not None else get_column_letter(i + 1)  # colonne sans en-tête : sa lettre
        while nom in vus:
            nom += f" ({get_column_letter(i + 1)})"
        vus.add(nom)
        noms.append(nom)

    def _cadre(rows, debut: int) -> pd.DataFrame:
        df = pd.DataFrame([list(r[:largeur]) + [None] * (largeur - len(r)) for r in rows], columns=noms, dtype=object)
        df.index = pd.RangeIndex(debut, debut + len(df), name="Ligne")
        return df

    au_dessus = _cadre(lignes[:i_ent], 1)
    groupes = {}
    if i_ent > 0 and any(isinstance(v, str) and v.strip() for v in lignes[i_ent - 1]):
        groupes = {noms[i]: str(v) for i, v in enumerate(lignes[i_ent - 1][:largeur]) if v is not None}
    return FeuilleOrigine(ws.title, ligne_entete, _cadre(donnees, ligne_entete + 1), au_dessus, groupes)


def lire_feuilles(data: bytes, titres: list[str], lignes_entete: dict | None = None) -> dict[str, FeuilleOrigine]:
    """{titre: FeuilleOrigine} pour les onglets demandés (noms exacts)."""
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        return {t: lire_feuille(wb[t], (lignes_entete or {}).get(t)) for t in titres}
    finally:
        wb.close()


def noms_onglets(data: bytes) -> list[str]:
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
       "p": "http://schemas.openxmlformats.org/package/2006/relationships"}


def _parties_atteintes(zin: zipfile.ZipFile, remplaces: dict[str, str], exclus: set[str]) -> set[str]:
    """Parties du paquet encore référencées, en suivant les relations depuis _rels/.rels."""
    noms = set(zin.namelist())

    def _rels(partie: str) -> str | None:
        chemin = "_rels/.rels" if partie == "" else posixpath.join(
            posixpath.dirname(partie), "_rels", posixpath.basename(partie) + ".rels")
        if chemin in remplaces:
            return remplaces[chemin]
        return zin.read(chemin).decode("utf-8") if chemin in noms else None

    atteintes, a_voir = set(), [""]
    while a_voir:
        partie = a_voir.pop()
        xml = _rels(partie)
        if xml is None:
            continue
        for r in ET.fromstring(xml).findall("p:Relationship", _NS):
            if r.get("TargetMode") == "External":
                continue
            cible = r.get("Target")
            chemin = cible.lstrip("/") if cible.startswith("/") else posixpath.normpath(
                posixpath.join(posixpath.dirname(partie), cible))
            if chemin in noms and chemin not in atteintes and chemin not in exclus:
                atteintes.add(chemin)
                a_voir.append(chemin)
    return atteintes


def extraire_onglets(data: bytes, titres: list[str]) -> bytes:
    """Copie du classeur réduite aux onglets demandés, SANS réécrire leur contenu : les fichiers XML
    des onglets gardés (valeurs, formules, mise en forme, validations) sont recopiés octet pour octet ;
    seuls les onglets retirés disparaissent de la liste du classeur. Si aucun onglet n'est à retirer,
    le fichier d'origine est renvoyé tel quel."""
    zin = zipfile.ZipFile(io.BytesIO(data))
    wb_xml = zin.read("xl/workbook.xml").decode("utf-8")
    rels_xml = zin.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    feuilles = [(e.get("name"), e.get("{%s}id" % _NS["r"]))
                for e in ET.fromstring(wb_xml).find("m:sheets", _NS)]
    inconnus = set(titres) - {n for n, _ in feuilles}
    if inconnus:
        raise ValueError("Onglet(s) introuvable(s) : " + ", ".join(sorted(inconnus)))
    retires = [rid for n, rid in feuilles if n not in titres]
    if not retires:
        return data

    cibles = {r.get("Id"): r.get("Target") for r in ET.fromstring(rels_xml).findall("p:Relationship", _NS)}
    fichiers_retires, parts_retirees = set(), set()
    for rid in retires:
        wb_xml = re.sub(r'<sheet [^>]*r:id="%s"[^>]*/>' % re.escape(rid), "", wb_xml)
        rels_xml = re.sub(r'<Relationship(?=[^>]*\sId="%s")[^>]*/>' % re.escape(rid), "", rels_xml)
        cible = cibles[rid]
        chemin = cible.lstrip("/") if cible.startswith("/") else posixpath.normpath(posixpath.join("xl", cible))
        rels_feuille = posixpath.join(posixpath.dirname(chemin), "_rels", posixpath.basename(chemin) + ".rels")
        fichiers_retires |= {chemin, rels_feuille}
        parts_retirees.add("/" + chemin)

    # La chaîne de calcul référence les onglets par position : retirée, Excel la reconstruit à l'ouverture.
    if "xl/calcChain.xml" in zin.namelist():
        fichiers_retires.add("xl/calcChain.xml")
        parts_retirees.add("/xl/calcChain.xml")
        rels_xml = re.sub(r'<Relationship [^>]*calcChain[^>]*/>', "", rels_xml)

    # Noms définis propres à un onglet (localSheetId = position) : renumérotés, ou retirés avec l'onglet.
    positions = [i for i, (n, _) in enumerate(feuilles) if n in titres]

    def _nom_defini(m: re.Match) -> str:
        local = re.search(r'localSheetId="(\d+)"', m.group(0))
        if not local:
            return m.group(0)
        ancien = int(local.group(1))
        if ancien not in positions:
            return ""
        return m.group(0).replace(local.group(0), 'localSheetId="%d"' % positions.index(ancien))

    wb_xml = re.sub(r"<definedName [^>]*>.*?</definedName>", _nom_defini, wb_xml, flags=re.S)
    # Onglet actif / premier onglet visible : remis au premier onglet gardé.
    wb_xml = re.sub(r'\s(activeTab|firstSheet)="\d+"', "", wb_xml)

    # Parties qui n'étaient utilisées que par les onglets retirés (dessins, images…) : retirées aussi.
    remplaces = {"xl/workbook.xml": wb_xml, "xl/_rels/workbook.xml.rels": rels_xml}
    atteintes = _parties_atteintes(zin, remplaces, fichiers_retires)
    for nom in zin.namelist():
        if nom.endswith("/") or nom == "[Content_Types].xml" or "_rels/" in nom:
            continue
        if nom not in atteintes and nom not in fichiers_retires:
            fichiers_retires.add(nom)
            parts_retirees.add("/" + nom)
    for nom in list(zin.namelist()):  # .rels d'une partie retirée
        if "_rels/" in nom and nom.endswith(".rels"):
            source = posixpath.join(posixpath.dirname(posixpath.dirname(nom)), posixpath.basename(nom)[:-5])
            if source in fichiers_retires:
                fichiers_retires.add(nom)

    ct_xml = zin.read("[Content_Types].xml").decode("utf-8")
    for part in parts_retirees:
        ct_xml = re.sub(r'<Override [^>]*PartName="%s"[^>]*/>' % re.escape(part), "", ct_xml)

    remplaces["[Content_Types].xml"] = ct_xml
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            if info.filename in fichiers_retires:
                continue
            contenu = remplaces.get(info.filename)
            zout.writestr(info, contenu.encode("utf-8") if contenu is not None else zin.read(info.filename))
    return out.getvalue()
