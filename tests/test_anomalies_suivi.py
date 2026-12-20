"""Fichier des anomalies du SUIVI TRACA : catégories et classeur Excel."""

import io
import unittest

import pandas as pd
from openpyxl import load_workbook

from traca.application import suivi_traca as cas_traca
from traca.domaine import anomalies_suivi
from traca.domaine import suivi_traca as stt


def _table():
    lignes = [
        # code, obs, % LIV, livré, contrôle
        ("A1", stt.OBS_DEP, 1.2, 1200, stt.CTRL_OK),
        ("A2", stt.OBS_ALERTE, 0.8, 800, f"{stt.CTRL_ECRIT} : a2 → A2"),
        ("A3", "", 0.3, 300, stt.CTRL_OK),
        ("-", stt.OBS_HORS, 0, 500, stt.CTRL_ABSENT),
        ("A5", stt.OBS_AUCUNE, 0, 0, ""),
        ("A6", stt.OBS_INCOH, 0.1, 100, stt.CTRL_OK),
        ("A7", stt.OBS_SANS_EST, 0, 50, stt.CTRL_OK),
    ]
    t = pd.DataFrame({c: [""] * len(lignes) for c in stt.FLAT_BASE})
    t["CODE PLANTEUR"] = [x[0] for x in lignes]
    t["OBSERVATION"] = [x[1] for x in lignes]
    t["% LIV"] = [x[2] for x in lignes]
    t["LIV TOTAL 2025-2026 (Kg)"] = [x[3] for x in lignes]
    t[stt.CONTROLE_COL] = [x[4] for x in lignes]
    t["CODE PLANTEUR LIVRAISON"] = ["=HYPERLINK(1)", "a2", "A3", "X9", "", "A6", "A7"]
    t[anomalies_suivi.SUGGESTION] = ["", "", "", "A9", "", "", ""]
    t["Ch.1 · LOT1 · POIDS"] = 0
    return t


class Categories(unittest.TestCase):
    def test_une_categorie_par_observation(self):
        cats = {c.feuille: c.lignes for c in anomalies_suivi.categories(_table())}
        self.assertEqual(list(cats["Hors registre"]["CODE PLANTEUR LIVRAISON"]), ["X9"])
        self.assertEqual(list(cats["Dépassement > 100 %"]["CODE PLANTEUR"]), ["A1"])
        self.assertEqual(list(cats["Alerte ≥ 70 %"]["CODE PLANTEUR"]), ["A2"])
        self.assertEqual(list(cats["Code plantation incohérent"]["CODE PLANTEUR"]), ["A6"])
        self.assertEqual(list(cats["Livré sans estimation"]["CODE PLANTEUR"]), ["A7"])
        self.assertEqual(list(cats["Code livraison à vérifier"]["CODE PLANTEUR"]), ["A2"])  # pas les absents
        self.assertEqual(list(cats["Aucune livraison"]["CODE PLANTEUR"]), ["A5"])
        # colonnes du planteur seulement, sans les blocs de chargement
        self.assertNotIn("Ch.1 · LOT1 · POIDS", cats["Hors registre"].columns)
        self.assertIn(anomalies_suivi.SUGGESTION, cats["Hors registre"].columns)

    def test_classeur(self):
        wb = load_workbook(io.BytesIO(cas_traca.anomalies_excel(_table(), "essai")))
        self.assertEqual(wb.sheetnames[0], "Résumé")
        self.assertEqual(len(wb.sheetnames), 8)
        ws = wb["Dépassement > 100 %"]
        self.assertIn("1 planteur", ws["A1"].value)
        # injection de formule neutralisée
        valeurs = [c.value for row in wb["Dépassement > 100 %"].iter_rows(min_row=4) for c in row]
        self.assertIn("'=HYPERLINK(1)", valeurs)
        self.assertFalse(any(isinstance(v, str) and v.startswith("=") for v in valeurs))


if __name__ == "__main__":
    unittest.main()