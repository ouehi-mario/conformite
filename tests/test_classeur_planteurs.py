"""Remplissage sur un petit classeur construit en mémoire (feuilles en anglais, colonnes manquantes)."""

import io
import unittest

import openpyxl

from traca.application.remplissage import remplir_par_planteur
from traca.infrastructure.excel.classeur_planteurs import SHEET_DST_NOMS, SHEET_SRC_NOMS, find_sheet


def classeur(feuille_src: str, feuille_dst: str, entetes_dst: list[str]) -> io.BytesIO:
    wb = openpyxl.Workbook()
    src = wb.active
    src.title = feuille_src
    src.append(["Code Producteur", "Code Plantation", "Aire (Ha)", "Section", "Estimation moyenne (kg)"])
    src.append(["P1", "P1-1", 1.5, "NORD", 900])
    src.append(["P1", "P1-2", 0.5, "SUD", 300])
    dst = wb.create_sheet(feuille_dst)
    dst.append(entetes_dst)
    dst.append(["P1", None, "KONE"][:len(entetes_dst)] if len(entetes_dst) == 3 else ["P1", "KONE"])
    dst.append(["P2", None, "SANS"][:len(entetes_dst)] if len(entetes_dst) == 3 else ["P2", "SANS"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


class Feuilles(unittest.TestCase):
    def test_alias(self):
        noms = ["Per farm", "Per farmer ", "Autre"]
        self.assertEqual(find_sheet(noms, SHEET_SRC_NOMS), "Per farm")
        self.assertEqual(find_sheet(noms, SHEET_DST_NOMS), "Per farmer ")
        self.assertEqual(find_sheet([" Par Plantation", "per farm"], SHEET_SRC_NOMS), " Par Plantation")
        self.assertIsNone(find_sheet(["Feuil1"], SHEET_SRC_NOMS))

    def test_per_farmer_sans_colonnes_a_remplir(self):
        out = io.BytesIO()
        res = remplir_par_planteur(classeur("Per farm", "Per farmer ", ["Farmer Code", None, "Nom Producteur"]),
                                   out, log=lambda _m: None)
        self.assertEqual((res["filled"], res["missing"]), (1, 1))
        self.assertIn("Total Area (Ha)", res["colonnes_ajoutees"])
        self.assertIn(("Planteur sans plantation", "P2", "SANS", "ligne 3"), res["anomalies_list"])
        ws = openpyxl.load_workbook(out)["Per farmer "]
        entetes = [c.value for c in ws[1]]
        self.assertEqual(entetes[:3], ["Farmer Code", None, "Nom Producteur"])  # existant intact
        ligne = dict(zip(entetes, [c.value for c in ws[2]]))
        self.assertEqual(ligne["Total Area (Ha)"], 2.0)
        self.assertEqual(ligne["Section"], "NORD")
        self.assertEqual(ligne["Estimation (kg)"], 1200)

    def test_noms_francais_inchanges(self):
        out = io.BytesIO()
        res = remplir_par_planteur(classeur("par plantation", "par planteur",
                                            ["farmer id", "Producer Name", "Total Area (Ha)"]),
                                   out, log=lambda _m: None)
        self.assertEqual(res["filled"], 1)
        self.assertNotIn("Total Area (Ha)", res["colonnes_ajoutees"])


if __name__ == "__main__":
    unittest.main()
