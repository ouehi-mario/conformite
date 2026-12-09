"""Ajout de colonnes à droite d'une feuille Excel, au niveau du XML : les cellules existantes ne sont
pas touchées ; seules les feuilles concernées sont réécrites, le reste du classeur est recopié octet
pour octet. Les textes sont écrits en « inlineStr » (la table des textes partagés n'est pas modifiée) ;
l'en-tête prend le style de la dernière cellule d'en-tête existante ; dimension, filtre automatique et
largeurs de colonnes sont étendus aux nouvelles colonnes."""

from __future__ import annotations

import io
import math
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

from openpyxl.utils import column_index_from_string, get_column_letter

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
       "p": "http://schemas.openxmlformats.org/package/2006/relationships"}


@dataclass
class NouvelleColonne:
    entete: str
    valeurs: dict[int, object] = field(default_factory=dict)  # {ligne Excel: valeur}
    largeur: float = 16


def cellule_xml(ref: str, v, style: str = "") -> str:
    s = f' s="{style}"' if style else ""
    if isinstance(v, bool):
        return f'<c r="{ref}"{s} t="b"><v>{int(v)}</v></c>'
    if isinstance(v, (int, float)) and not (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return f'<c r="{ref}"{s}><v>{repr(float(v)) if isinstance(v, float) else v}</v></c>'
    texte = escape(str(v))
    return f'<c r="{ref}"{s} t="inlineStr"><is><t xml:space="preserve">{texte}</t></is></c>'


def _derniere_colonne(xml: str) -> int:
    refs = re.findall(r'<c r="([A-Z]{1,3})\d+"', xml)
    return max((column_index_from_string(c) for c in refs), default=0)


def _feuille_avec_colonnes(xml: str, colonnes: list[NouvelleColonne], ligne_entete: int) -> str:
    xml = xml.replace("<sheetData/>", "<sheetData></sheetData>", 1)
    debut, fin = xml.index("<sheetData"), xml.index("</sheetData>")
    donnees = xml[debut:fin]
    premiere = _derniere_colonne(donnees) + 1
    derniere = premiere + len(colonnes) - 1
    lettres = [get_column_letter(premiere + i) for i in range(len(colonnes))]

    style_entete = ""
    m = re.search(rf'<row r="{ligne_entete}"[^>]*>(.*?)</row>', donnees, flags=re.S)
    if m:
        styles = re.findall(r'<c r="[A-Z]+\d+"(?:\s+[^>]*?)?\ss="(\d+)"', m.group(1))
        style_entete = styles[-1] if styles else ""

    a_ecrire: dict[int, list[str]] = {}
    for lettre, col in zip(lettres, colonnes):
        a_ecrire.setdefault(ligne_entete, []).append(cellule_xml(f"{lettre}{ligne_entete}", col.entete, style_entete))
        for ligne, v in col.valeurs.items():
            a_ecrire.setdefault(int(ligne), []).append(cellule_xml(f"{lettre}{ligne}", v))

    vues = set()

    def _ligne(m: re.Match) -> str:
        n = int(m.group(1))
        vues.add(n)
        ajout = "".join(a_ecrire.get(n, []))
        row = m.group(0)
        if not ajout:
            return row
        row = re.sub(r'(<row [^>]*?\sspans=")(\d+):(\d+)"', lambda s: f'{s.group(1)}{s.group(2)}:{derniere}"', row, count=1)
        if row.endswith("/>"):
            return row[:-2] + ">" + ajout + "</row>"
        return row[: -len("</row>")] + ajout + "</row>"

    donnees = re.sub(r'<row r="(\d+)"(?:[^>]*/>|[^>]*>.*?</row>)', _ligne, donnees, flags=re.S)
    manquantes = sorted(n for n in a_ecrire if n not in vues)
    if manquantes:  # lignes absentes du XML : insérées à leur place
        lignes = re.findall(r'<row r="\d+"(?:[^>]*/>|[^>]*>.*?</row>)', donnees, flags=re.S)
        toutes = {int(re.match(r'<row r="(\d+)"', r).group(1)): r for r in lignes}
        for n in manquantes:
            toutes[n] = f'<row r="{n}">' + "".join(a_ecrire[n]) + "</row>"
        donnees = donnees[: donnees.index(">") + 1] + "".join(toutes[n] for n in sorted(toutes))

    tete, queue = xml[:debut], xml[fin:]

    fin_lettre = get_column_letter(derniere)

    def _etendre(m: re.Match) -> str:
        a, b = m.group(2).split(":") if ":" in m.group(2) else (m.group(2), m.group(2))
        lig_b = re.match(r"\$?[A-Z]+\$?(\d+)", b)
        return f'{m.group(1)}="{a}:{fin_lettre}{lig_b.group(1) if lig_b else ""}"'

    tete = re.sub(r'(<dimension ref)="([^"]*)"', _etendre, tete, count=1)
    queue = re.sub(r'(<autoFilter ref)="([^"]*)"', _etendre, queue, count=1)

    cols = "".join(f'<col min="{premiere + i}" max="{premiere + i}" width="{c.largeur}" customWidth="1"/>'
                   for i, c in enumerate(colonnes))
    if "<cols>" in tete:
        tete = tete.replace("</cols>", cols + "</cols>", 1)
    else:
        tete = tete + "<cols>" + cols + "</cols>"
    return tete + donnees + queue


def ajouter_colonnes(data: bytes, ajouts: dict[str, list[NouvelleColonne]], ligne_entete: int = 1) -> bytes:
    """Copie du classeur avec les colonnes ajoutées : {nom exact de l'onglet: [NouvelleColonne…]}."""
    ajouts = {t: c for t, c in ajouts.items() if c}
    if not ajouts:
        return data
    zin = zipfile.ZipFile(io.BytesIO(data))
    rels = {r.get("Id"): r.get("Target") for r in
            ET.fromstring(zin.read("xl/_rels/workbook.xml.rels")).findall("p:Relationship", _NS)}
    chemins = {}
    for e in ET.fromstring(zin.read("xl/workbook.xml")).find("m:sheets", _NS):
        cible = rels[e.get("{%s}id" % _NS["r"])]
        chemins[e.get("name")] = cible.lstrip("/") if cible.startswith("/") else posixpath.normpath(
            posixpath.join("xl", cible))
    inconnus = set(ajouts) - set(chemins)
    if inconnus:
        raise ValueError("Onglet(s) introuvable(s) : " + ", ".join(sorted(inconnus)))
    remplaces = {chemins[t]: _feuille_avec_colonnes(zin.read(chemins[t]).decode("utf-8"), c, ligne_entete)
                 .encode("utf-8") for t, c in ajouts.items()}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            zout.writestr(info, remplaces.get(info.filename, zin.read(info.filename)))
    return out.getvalue()
