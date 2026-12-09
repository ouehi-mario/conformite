import io
import re
import unittest
import zipfile

import openpyxl
import pandas as pd
from openpyxl.formatting.rule import FormulaRule

from traca.domaine.conformite import MOTIF_SANS_PLANTATION, retraits_registre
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


if __name__ == "__main__":
    unittest.main()
