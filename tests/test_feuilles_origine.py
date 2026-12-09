"""Restitution sans modification des feuilles d'origine (registre Fairtrade, registre GMR)."""

import io
import unittest

import openpyxl

from traca.infrastructure.fichiers import RACINE

FAIRTRADE = sorted(RACINE.glob("*[Ff]airtrade*.xlsx"))


def verifier_identique(test: unittest.TestCase, data: bytes, feuilles) -> int:
    """Chaque cellule non vide du fichier se retrouve à l'identique (valeur et type). Renvoie le nombre
    de cellules comparées."""
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    n = 0
    for f in feuilles:
        ws = wb[f.titre]
        for r in range(1, ws.max_row + 1):
            for c in range(1, ws.max_column + 1):
                v = ws.cell(r, c).value
                if v is None:
                    continue
                if r == f.ligne_entete:
                    test.assertEqual(f.tableau.columns[c - 1], str(v))
                    continue
                cadre = f.au_dessus if r < f.ligne_entete else f.tableau
                lu = cadre.loc[r].iloc[c - 1]
                test.assertEqual((lu, type(lu)), (v, type(v)), f"{f.titre} {ws.cell(r, c).coordinate}")
                n += 1
    return n


@unittest.skipUnless(FAIRTRADE, "aucun registre Fairtrade dans le dossier du projet")
class Fairtrade(unittest.TestCase):
    def setUp(self):
        self.data = FAIRTRADE[0].read_bytes()

    def test_lecture_sans_modification(self):
        from traca.application.fairtrade import lire_feuilles_origine
        feuilles = lire_feuilles_origine(self.data)
        self.assertEqual(list(feuilles), ["Producteurs", "Plantations"])
        self.assertEqual(feuilles["Producteurs"].ligne_entete, 3)
        self.assertEqual(feuilles["Plantations"].ligne_entete, 1)
        self.assertGreater(verifier_identique(self, self.data, feuilles.values()), 0)

    def test_export_identique(self):
        from traca.application.fairtrade import extraire_feuilles
        self.assertEqual(extraire_feuilles(self.data), self.data)  # seuls les 2 onglets : fichier inchangé
        a = openpyxl.load_workbook(io.BytesIO(self.data))
        b = openpyxl.load_workbook(io.BytesIO(extraire_feuilles(self.data)))
        self.assertEqual(b.sheetnames, ["Producteurs", "Plantations"])
        for titre in b.sheetnames:
            for ra, rb in zip(a[titre].iter_rows(values_only=True), b[titre].iter_rows(values_only=True)):
                self.assertEqual(ra, rb)

    def test_pas_un_registre_fairtrade(self):
        from traca.application.fairtrade import lire_feuilles_origine
        wb = openpyxl.Workbook()
        buf = io.BytesIO()
        wb.save(buf)
        with self.assertRaises(ValueError):
            lire_feuilles_origine(buf.getvalue())


GMR = sorted(RACINE.glob("GMR*.xlsx"))


@unittest.skipUnless(GMR, "aucun fichier GMR dans le dossier du projet")
class ExtractionOnglets(unittest.TestCase):
    """L'export retire des onglets sans réécrire ceux qui sont gardés."""

    def test_onglets_gardes_identiques_et_paquet_coherent(self):
        import posixpath
        import re
        import xml.etree.ElementTree as ET
        import zipfile

        from traca.application.gmr import extraire_feuilles
        data = GMR[0].read_bytes()
        za, zb = zipfile.ZipFile(io.BytesIO(data)), zipfile.ZipFile(io.BytesIO(extraire_feuilles(data)))
        gardes = [n for n in zb.namelist() if n.startswith("xl/worksheets/sheet")]
        self.assertEqual(len(gardes), 3)
        for n in gardes:
            self.assertEqual(za.read(n), zb.read(n), n)  # octet pour octet
        noms = set(zb.namelist())
        ct = zb.read("[Content_Types].xml").decode()
        self.assertEqual([o for o in re.findall(r'PartName="([^"]+)"', ct) if o.lstrip("/") not in noms], [])
        ns = "{http://schemas.openxmlformats.org/package/2006/relationships}"
        for n in noms:
            if not n.endswith(".rels"):
                continue
            source = posixpath.join(posixpath.dirname(posixpath.dirname(n)), posixpath.basename(n)[:-5])
            for r in ET.fromstring(zb.read(n)).findall(ns + "Relationship"):
                if r.get("TargetMode") == "External":
                    continue
                t = r.get("Target")
                cible = t.lstrip("/") if t.startswith("/") else posixpath.normpath(
                    posixpath.join(posixpath.dirname(source), t))
                self.assertIn(cible, noms, f"{n} -> {t}")


if __name__ == "__main__":
    unittest.main()
