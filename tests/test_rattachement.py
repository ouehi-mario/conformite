import io
import unittest

import openpyxl

from traca.application import rattachement as cas
from traca.domaine.rattachement import producteur_du_code


def _ocean() -> bytes:
    wb = openpyxl.Workbook()
    pf = wb.active
    pf.title = "Per Farmer"
    pf.append(["Farmer Code", "Farmer Name", "Total Area (Ha)", "Gender", "Section ", "#farms",
               "Average Yield (kg/ha)", "Estimation (kg)"])
    pf.append(["CL-0001", "A", 2.0, "M", "S1", 1, 500, 1000])     # ligne 2
    pf.append(["CL-0002", "B", 3.0, "F", "S2", 1, 600, 1800])     # ligne 3 : a reçu la parcelle de CL-0001
    pf.append(["CL-0003", "C", 1.0, "M", "S3", 1, 700, 700])      # ligne 4
    pa = wb.create_sheet("Per Farm")
    pa.append(["Farmer Code", "Farm Code", "Area (Ha)", "Gender", "Section ", "Average Yield (kg/ha)",
               "Average Estimation (kg)", "Longitude", "Latitude"])
    pa.append(["CL-0002", "CL-0001 _P1", 2.0, "F", "S2", 500, 1000, -8.0, 6.0])    # 2 : à rattacher à CL-0001
    pa.append(["CL-0002", "CL-0002 _P1", 3.0, "F", "S2", 600, 1800, -8.1, 6.1])    # 3 : bien rattachée
    pa.append(["CL-0003", "CL-0009 _P1", 1.0, "M", "S3", 700, 700, -8.2, 6.2])     # 4 : CL-0009 absent de Per Farmer
    pa.append(["CL-0001", "CL-0003 _P1", 4.0, "M", "S1", 100, 400, -8.3, 6.3])     # 5 : GPS du RA différent
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _ra() -> bytes:
    wb = openpyxl.Workbook()
    u = wb.active
    u.title = "3. Unité agricole"
    u.append(["Registre RA"])
    u.append(["1. Identifiant interne unique", "x", "y", "2. Identifiant d'unite agricole", "z",
              "3. Superficie de l'unité agricole (ha)", "4. Latitude", "5. Longitude"])
    u.append(["CL_0001", None, None, "CL_0001", None, 2.01, 6.0005, -8.0005])
    u.append(["CL_0002", None, None, "CL_0002", None, 3.0, 6.1, -8.1])
    u.append(["CL_0003", None, None, "CL_0003", None, 4.0, 7.0, -9.0])
    u.append(["CL_0009", None, None, "CL_0009", None, 1.0, 6.2, -8.2])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


class TestRattachement(unittest.TestCase):
    def test_producteur_du_code(self):
        self.assertEqual(producteur_du_code("CL-0025 _P1"), "CL-0025")
        self.assertEqual(producteur_du_code("TH2_0001 _"), "TH2_0001")
        self.assertEqual(producteur_du_code("AT_0002_P1"), "AT_0002")
        self.assertEqual(producteur_du_code("AT_0003 P2"), "AT_0003")
        self.assertEqual(producteur_du_code("AT_0002"), "AT_0002")
        self.assertEqual(producteur_du_code(None), "")

    def test_classement(self):
        t = cas.analyser(_ocean(), _ra()).parcelles.set_index("Ligne OCEAN")
        self.assertEqual(list(t.index), [2, 4, 5])
        self.assertEqual(t.at[2, "Décision"], cas.RATTACHER)
        self.assertEqual(t.at[2, "Planteur proposé"], "CL-0001")  # écrit comme dans Per Farmer
        self.assertEqual(t.at[4, "Décision"], cas.A_VERIFIER)
        self.assertIn("absent de « Per farmer »", t.at[4, "Motif"])
        self.assertFalse(t.at[4, "_rattachable"])
        self.assertEqual(t.at[5, "Décision"], cas.A_VERIFIER)
        self.assertIn("GPS différent du RA", t.at[5, "Motif"])

    def test_copie_et_totaux(self):
        src = _ocean()
        an = cas.analyser(src, _ra())
        out, recap = cas.rattacher(src, an, {2})
        wb = openpyxl.load_workbook(io.BytesIO(out))
        pa, pf = wb["Per Farm"], wb["Per Farmer"]
        self.assertEqual([pa["A2"].value, pa["D2"].value, pa["E2"].value], ["CL-0001", "M", "S1"])
        self.assertEqual(pa["A3"].value, "CL-0002")
        # CL-0001 : sa parcelle (2 ha, 1000 kg) + CL-0003 _P1 encore sous lui (4 ha, 400 kg)
        self.assertEqual([pf["C2"].value, pf["F2"].value, pf["H2"].value], [6.0, 2, 1400.0])
        self.assertAlmostEqual(pf["G2"].value, 1400 / 6)
        self.assertEqual([pf["C3"].value, pf["F3"].value, pf["H3"].value], [3.0, 1, 1800.0])
        self.assertEqual(pf["C4"].value, 1.0)                     # CL-0003 non touché
        self.assertEqual(set(recap["Planteur"]), {"CL-0001", "CL-0002"})
        self.assertEqual(openpyxl.load_workbook(io.BytesIO(src))["Per Farm"]["A2"].value, "CL-0002")  # source intacte

    def test_remplacer_par_le_ra(self):
        src = _ocean()
        an = cas.analyser(src, _ra())
        t = an.parcelles.set_index("Ligne OCEAN")
        self.assertTrue(t.at[5, "_remplacable"] and t.at[5, "_seulement_valeurs"])
        self.assertFalse(t.at[2, "_remplacable"])               # superficie et GPS concordent déjà
        out, _ = cas.rattacher(src, an, {5}, {5})
        wb = openpyxl.load_workbook(io.BytesIO(out))
        pa, pf = wb["Per Farm"], wb["Per Farmer"]
        # Farmer Code, superficie, estimation (rendement 100 × 4 ha), longitude, latitude
        self.assertEqual([pa["A5"].value, pa["C5"].value, pa["G5"].value, pa["H5"].value, pa["I5"].value],
                         ["CL-0003", 4.0, 400.0, -9.0, 7.0])
        # CL-0003 : CL-0009 _P1 (1 ha, 700 kg) + CL-0003 _P1 (4 ha, 400 kg)
        self.assertEqual([pf["C4"].value, pf["F4"].value, pf["H4"].value], [5.0, 2, 1100.0])
        an2 = cas.analyser(out, _ra())
        self.assertNotIn(5, set(an2.parcelles["Ligne OCEAN"]))  # bien rattachée désormais
        with self.assertRaises(ValueError):
            cas.rattacher(src, an, set(), {2})

    def test_surlignage_et_onglet_modifications(self):
        src = _ocean()
        out, _ = cas.rattacher(src, cas.analyser(src, _ra()), {2})
        wb = openpyxl.load_workbook(io.BytesIO(out))
        pa, pf = wb["Per Farm"], wb["Per Farmer"]
        orange = lambda c: c.fill.fgColor.rgb == "FFFFC000"
        self.assertTrue(orange(pa["A2"]) and orange(pa["D2"]) and orange(pf["C2"]))
        self.assertFalse(orange(pa["A3"]) or orange(pa["B2"]))
        self.assertFalse(orange(pf["C3"]))                     # total de CL-0002 inchangé (3 ha) : pas surligné
        self.assertEqual(wb.sheetnames, ["Per Farmer", "Per Farm", "Modifications"])
        m = list(wb["Modifications"].iter_rows(values_only=True))
        self.assertEqual(m[0][:3], ("Onglet", "Cellule", "Ligne"))
        self.assertIn(("Per Farm", "A2", 2, "CL-0001 _P1", "Farmer Code", "CL-0002", "CL-0001", "Rattachement"), m)
        self.assertTrue(any(r[0] == "Per Farmer" and r[1] == "C2" and r[7] == "Total recalculé" for r in m))

    def test_refuse_planteur_absent(self):
        src = _ocean()
        with self.assertRaises(ValueError):
            cas.rattacher(src, cas.analyser(src, _ra()), {4})


if __name__ == "__main__":
    unittest.main()
