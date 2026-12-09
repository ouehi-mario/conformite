"""Tests de bout en bout sur les classeurs du dossier du projet (ignorés s'ils sont absents)."""

import io
import unittest

from traca.application import remplissage, sources, suivi
from traca.infrastructure.fichiers import RACINE

OCEANTRACE = sorted(RACINE.glob("OceanTrace*.xls[mx]"))
REGISTRES = [p for p in remplissage.registres_a_remplir() if "FT_RA" in p.name]


@unittest.skipUnless(OCEANTRACE, "aucun classeur OceanTrace dans le dossier du projet")
class SuiviOceanTrace(unittest.TestCase):
    def test_chargement_et_suivi(self):
        reg, liv = sources.charger_oceantrace(OCEANTRACE[0].read_bytes())
        liv = sources.rapprocher(reg, liv)
        res, excel = suivi.calculer_suivi(reg, liv, "max", 0.7, False)
        self.assertGreater(len(reg), 0)
        self.assertGreater(len(liv), 0)
        self.assertEqual(len(res["planteurs"]), res["planteurs"]["Code planteur"].nunique())
        self.assertTrue(excel[:2] == b"PK")  # fichier .xlsx (zip)


@unittest.skipUnless(REGISTRES, "aucun registre FT_RA à remplir dans le dossier du projet")
class Remplissage(unittest.TestCase):
    def test_remplir(self):
        out = io.BytesIO()
        res = remplissage.remplir_par_planteur(io.BytesIO(REGISTRES[0].read_bytes()), out, log=lambda _m: None)
        self.assertGreater(res["filled"], 0)
        self.assertGreater(len(out.getvalue()), 0)


if __name__ == "__main__":
    unittest.main()
