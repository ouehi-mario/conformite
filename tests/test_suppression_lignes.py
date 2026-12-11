import io
import re
import unittest
import zipfile

import openpyxl
import pandas as pd
from openpyxl.formatting.rule import FormulaRule
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table

from traca.domaine.conformite import MOTIF_PLANTATIONS_ABSENTES, MOTIF_SANS_PLANTATION, retraits_registre
from traca.infrastructure.excel.suppression_lignes import supprimer_lignes


def _classeur() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Per farmer "
    ws.append(["Farmer Code", None, "Nom"])
    for i in range(1, 9):
        ws.append([f"ECA{i}", f"=TRIM(A{i + 1})", f"Nom {i}"])
    ws.auto_filter.ref = "A1:C9"
    ws.conditional_formatting.add("C5:C9", FormulaRule(formula=['C5="Nom 9"']))
    ws.merge_cells("A12:B12")
    autre = wb.create_sheet("Per farm")
    autre.append(["Code Producteur"])
    autre.append([1.234567890123])
    out = io.BytesIO()
    wb.save(out)
    # B3:B9 en formule partagée, comme Excel l'enregistre
    z = zipfile.ZipFile(io.BytesIO(out.getvalue()))
    res = io.BytesIO()
    with zipfile.ZipFile(res, "w") as zo:
        for info in z.infolist():
            d = z.read(info.filename)
            if info.filename == "xl/worksheets/sheet1.xml":
                x = d.decode()
                x = x.replace("<f>TRIM(A3)</f>", '<f t="shared" ref="B3:B9" si="0">TRIM(A3)</f>')
                x = re.sub(r"<f>TRIM\(A([4-9])\)</f>", '<f t="shared" si="0"/>', x)
                d = x.encode()
            zo.writestr(info, d)
    return res.getvalue()


class TestSupprimerLignes(unittest.TestCase):
    def test_lignes_formules_et_plages(self):
        src = _classeur()
        out = supprimer_lignes(src, {"Per farmer ": {3, 5}})  # ECA2 et ECA4 ; ligne 3 = maître partagé
        wb = openpyxl.load_workbook(io.BytesIO(out))
        ws = wb["Per farmer "]
        self.assertEqual([c.value for c in ws["A"][1:7]], ["ECA1", "ECA3", "ECA5", "ECA6", "ECA7", "ECA8"])
        self.assertEqual([c.value for c in ws["B"][1:7]], [f"=TRIM(A{r})" for r in range(2, 8)])
        self.assertEqual(ws.auto_filter.ref, "A1:C7")
        self.assertEqual([str(r.sqref) for r in ws.conditional_formatting], ["C4:C7"])
        self.assertEqual(ws.conditional_formatting._cf_rules[list(ws.conditional_formatting._cf_rules)[0]][0].formula,
                         ['C4="Nom 9"'])
        self.assertEqual([str(m) for m in ws.merged_cells.ranges], ["A10:B10"])
        zi, zo = zipfile.ZipFile(io.BytesIO(src)), zipfile.ZipFile(io.BytesIO(out))
        self.assertEqual(zi.read("xl/worksheets/sheet2.xml"), zo.read("xl/worksheets/sheet2.xml"))

    def test_rien_a_retirer(self):
        src = _classeur()
        self.assertIs(supprimer_lignes(src, {"Per farmer ": set()}), src)


class TestRetraits(unittest.TestCase):
    def test_absents_puis_sans_plantation(self):
        pl = pd.DataFrame({"Farmer Code": ["ECA1", "ECA2", "ECA3", "ECA4"]}, index=pd.RangeIndex(2, 6, name="Ligne"))
        parents = pd.Series(["ECA1", "ECA2", "ECA2"], index=[2, 3, 4], dtype=object)
        retraits, plantations = retraits_registre(pl, "Farmer Code", {"ECA2"}, "Absent du RA et du FT", parents)
        self.assertEqual(retraits[["Ligne OCEAN", "Farmer Code", "Motif du retrait"]].values.tolist(), [
            [3, "ECA2", "Absent du RA et du FT"], [4, "ECA3", MOTIF_SANS_PLANTATION],
            [5, "ECA4", MOTIF_SANS_PLANTATION]])
        self.assertEqual(plantations, [3, 4])


    def test_retraits_plantations_absentes(self):
        pl = pd.DataFrame({"Farmer Code": ["ECA1", "ECA2", "ECA3"]}, index=pd.RangeIndex(2, 5, name="Ligne"))
        parents = pd.Series(["ECA1", "ECA2", "ECA2", "ECA3"], index=[2, 3, 4, 5], dtype=object)
        # plantation de la ligne 2 (seule plantation d'ECA1) et ligne 4 (une des deux d'ECA2) absentes
        retraits, plantations = retraits_registre(pl, "Farmer Code", set(), "Absent du RA", parents, {2, 4})
        self.assertEqual(retraits[["Farmer Code", "Motif du retrait"]].values.tolist(),
                         [["ECA1", MOTIF_PLANTATIONS_ABSENTES]])
        self.assertEqual(plantations, [2, 4])


def _xml(data: bytes, partie: str) -> str:
    return zipfile.ZipFile(io.BytesIO(data)).read(partie).decode("utf-8")


def _sqref_mfc(xml: str) -> set[str]:
    return set(re.search(r'<conditionalFormatting sqref="([^"]*)"', xml).group(1).split())


class TestRecalageFormules(unittest.TestCase):
    """Comme une suppression de lignes dans Excel (et non un copier-coller)."""

    def _classeur(self) -> bytes:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Per farm"
        for i in range(1, 11):
            ws.cell(i, 1, i)
        ws["B1"], ws["B6"], ws["B7"], ws["B8"], ws["B9"] = "=SUM(A2:A10)", "=SUM(A2:A4)", "=Autre!A7", "=$A$10", "=$A$5"
        ws.conditional_formatting.add("Q8 P2:P10", FormulaRule(formula=['SEARCH("OUI",P2)']))
        dv = DataValidation(type="list", formula1='"OUI,NON"')
        dv.add("C5")
        ws.add_data_validation(dv)
        ws.auto_filter.ref = "A1:B10"
        wb.create_sheet("Autre")["A7"] = "x"
        wb.defined_names["zone"] = DefinedName("zone", attr_text="'Per farm'!$A$1:$B$10")
        tampon = io.BytesIO()
        wb.save(tampon)
        return tampon.getvalue()

    def test_references(self):
        out = supprimer_lignes(self._classeur(), {"Per farm": {3, 5}})
        ws = openpyxl.load_workbook(io.BytesIO(out))["Per farm"]
        self.assertEqual([ws[c].value for c in ("B1", "B4", "B5", "B6", "B7")],
                         ["=SUM(A2:A8)", "=SUM(A2:A3)", "=Autre!A7", "=$A$8", "=#REF!"])
        x = _xml(out, "xl/worksheets/sheet1.xml")
        self.assertEqual(_sqref_mfc(x), {"P2:P8", "Q6"})
        self.assertIn('SEARCH("OUI",P2)', x)       # formule de MFC toujours relative au coin haut-gauche (P2)
        self.assertNotIn("<dataValidation ", x)     # sa seule cellule (C5) est supprimée
        self.assertIn("'Per farm'!$A$1:$B$8", _xml(out, "xl/workbook.xml"))

    def test_plusieurs_lignes_avant_la_mfc(self):
        out = supprimer_lignes(self._classeur(), {"Per farm": {2, 3, 4}})  # plantait (formule hors limites)
        x = _xml(out, "xl/worksheets/sheet1.xml")
        self.assertEqual(_sqref_mfc(x), {"P2:P7", "Q5"})
        self.assertIn('SEARCH("OUI",P2)', x)

    def test_tableau_excel_refuse(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Per farm"
        ws.append(["Code", "Aire"])
        for i in range(5):
            ws.append([f"C{i}", i])
        ws.add_table(Table(displayName="T1", ref="A1:B6"))
        tampon = io.BytesIO()
        wb.save(tampon)
        with self.assertRaisesRegex(ValueError, "tableau Excel"):
            supprimer_lignes(tampon.getvalue(), {"Per farm": {3}})


if __name__ == "__main__":
    unittest.main()
