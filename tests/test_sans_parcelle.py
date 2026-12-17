import io
import unittest

import openpyxl

from traca.application import sans_parcelle as cas


def _registre() -> bytes:
    wb = openpyxl.Workbook()
    pf = wb.active
    pf.title = "Per Farmer"
    pf.append(["Farmer Code", "Farmer Name"])
    for code, nom in [("AT_0001", "A"), ("AT_0002 ", "B"), ("CL-0003", "C"), ("AT_0004", "D"), (None, None)]:
        pf.append([code, nom])
    pa = wb.create_sheet("Per Farm")
    pa.append(["Code Plantation", "Code Producteur"])
    for plantation, planteur in [("AT_0001 _P1", "AT_0001"), ("at_0002 _P1", "at_0002"),
                                 ("CL_0003 _P1", "CL_0003"), ("ZZ_0009 _P1", "ZZ_0009")]:
        pa.append([plantation, planteur])
    wb.create_sheet("Autre").append(["gardé"])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


class TestSansParcelle(unittest.TestCase):
    def test_analyse(self):
        an = cas.analyser(_registre())
        self.assertEqual(an.nb_planteurs, 4)
        self.assertEqual(an.nb_parcelles, 4)
        # AT_0002 retrouvé malgré l'espace et la casse ; CL-0003 seulement à un format près ; ligne vide ignorée
        self.assertEqual(list(an.planteurs["Ligne OCEAN"]), [4, 5])
        self.assertEqual(list(an.planteurs["Motif"]), [cas.A_VERIFIER, cas.SANS_PARCELLE])
        self.assertEqual(list(an.orphelines["Code Producteur"]), ["CL_0003", "ZZ_0009"])
        self.assertEqual(list(an.orphelines["Motif"]), [cas.A_VERIFIER_PARCELLE, cas.SANS_PRODUCTEUR])
        self.assertEqual(list(an.orphelines["Ligne OCEAN"]), [4, 5])

    def test_copie_sans_planteurs(self):
        src = _registre()
        an = cas.analyser(src)
        wb = openpyxl.load_workbook(io.BytesIO(cas.registre_nettoye(src, an, {5}, {5})))
        self.assertEqual([r[0] for r in wb["Per Farmer"].iter_rows(values_only=True)],
                         ["Farmer Code", "AT_0001", "AT_0002 ", "CL-0003"])
        self.assertEqual([r[1] for r in wb["Per Farm"].iter_rows(values_only=True)],
                         ["Code Producteur", "AT_0001", "at_0002", "CL_0003"])
        self.assertEqual(wb["Autre"]["A1"].value, "gardé")
        self.assertEqual(openpyxl.load_workbook(io.BytesIO(src))["Per Farmer"].max_row, 5)  # source intacte

    def test_refuse_planteur_avec_parcelle(self):
        src = _registre()
        with self.assertRaises(ValueError):
            cas.registre_nettoye(src, cas.analyser(src), {2})
        with self.assertRaises(ValueError):
            cas.registre_nettoye(src, cas.analyser(src), parcelles={2})


if __name__ == "__main__":
    unittest.main()
