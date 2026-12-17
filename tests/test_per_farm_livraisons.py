import io
import unittest

import openpyxl
import pandas as pd

from traca.application.sources import plantations_du_registre
from traca.domaine import suivi_traca as stt
from traca.domaine.livraisons import attribuer_par_plantation, plantations_par_cle, prepare_livraison
from traca.domaine.registre import prepare_registre


def _livraisons() -> pd.DataFrame:
    return prepare_livraison(pd.DataFrame({
        "Export lot N°/Connaissement": ["L1", "L1", "L1"],
        "Date of purchase from cooperative": ["22/11/2026"] * 3,
        "Farmer_ID": ["DO-0012", "DO-0013", "DO-0020"],
        "Farm_ID": ["DO-0003 _P1", "DO-0013 _P1", "DO-0099 _P1"],
        "Net Weight (KG)": [100, 200, 300]}))


class TestPerFarm(unittest.TestCase):
    def test_plantations_par_cle(self):
        m = plantations_par_cle(["DO-0003 _P1", "do_0004 _p1", "X-1 _P1", "X-1 _P1"],
                                ["DO-0003", "DO-0004", "A", "B"])
        self.assertEqual(m, {"DO|3|P|1": "DO-0003", "DO|4|P|1": "DO-0004"})  # X-1 _P1 ambigu : ignoré

    def test_attribution(self):
        liv = attribuer_par_plantation(_livraisons(), plantations_par_cle(
            ["DO-0003_P1", "DO-0013 _P1"], ["DO-0003", "DO-0013"]))
        self.assertEqual(list(liv["farmer_id"]), ["DO-0003", "DO-0013", "DO-0020"])
        self.assertEqual(list(liv["code_per_farm"]), ["DO-0012", "", ""])
        self.assertEqual(list(liv["farmer_id_brut"]), ["DO-0012", "DO-0013", "DO-0020"])

    def test_registre_sans_per_farm(self):
        wb = openpyxl.Workbook()
        wb.active.title = "Registre"
        out = io.BytesIO()
        wb.save(out)
        self.assertEqual(plantations_du_registre(out.getvalue()), {})
        wb.create_sheet("Per Farm ").append(["Farmer Code", "Farm Code"])
        wb["Per Farm "].append(["DO-0003", "DO-0003 _P1"])
        out = io.BytesIO()
        wb.save(out)
        self.assertEqual(plantations_du_registre(out.getvalue()), {"DO|3|P|1": "DO-0003"})

    def test_controle_suivi(self):
        reg = prepare_registre(pd.DataFrame({"Farmer Code": ["DO-0003", "DO-0013"], "Farmer Name": ["A", "B"]}))
        liv = attribuer_par_plantation(_livraisons(), plantations_par_cle(["DO-0003 _P1"], ["DO-0003"]))
        t = stt.build(reg, liv)["table"].set_index("_cle")
        self.assertEqual(t.at["DO-0003", stt.CONTROLE_COL], f"{stt.CTRL_PER_FARM} : DO-0012 → DO-0003")
        self.assertEqual(t.at["DO-0003", "CODE PLANTEUR LIVRAISON"], "DO-0012")
        self.assertEqual(t.at["DO-0003", "LIV TOTAL 2025-2026 (Kg)"], 100)
        self.assertEqual(t.at["DO-0013", stt.CONTROLE_COL], stt.CTRL_OK)


if __name__ == "__main__":
    unittest.main()
