"""Format français des nombres, de la date du jour et de la campagne ; résumé de conformité de l'accueil."""

import os
import unittest
from datetime import date
from unittest import mock

import pandas as pd

from traca.application.conformite import OC_PLANTEURS, OC_PLANTATIONS, Colonne, Resultat, Verification, \
    planteurs_conformes
from traca.domaine.conformite import ABSENT, FORMAT_DIFFERENT, TROUVE, Comparaison
from traca.presentation.streamlit.format import campagne, date_du_jour, fmt, pct

NBSP = "\u00a0"


class TestFormat(unittest.TestCase):
    def test_milliers_et_decimales(self):
        self.assertEqual(fmt(3842), f"3{NBSP}842")
        self.assertEqual(fmt(1234567.891, 2), f"1{NBSP}234{NBSP}567,89")
        self.assertEqual(fmt(None), "-")

    def test_pourcentage(self):
        self.assertEqual(pct(0.714), f"71,4{NBSP}%")
        self.assertEqual(pct(0.7, 0), f"70{NBSP}%")

    def test_date_du_jour(self):
        self.assertEqual(date_du_jour(date(2026, 12, 16)), "Mercredi 16 décembre 2026")

    def test_campagne(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TRACA_CAMPAGNE", None)
            self.assertEqual(campagne(date(2026, 12, 16)), "2026-2027")
            self.assertEqual(campagne(date(2027, 3, 1)), "2026-2027")
            self.assertEqual(campagne(date(2027, 10, 1)), "2027-2028")
        with mock.patch.dict(os.environ, {"TRACA_CAMPAGNE": "2025-2026"}):
            self.assertEqual(campagne(date(2026, 12, 16)), "2025-2026")


def _comp(statuts: dict[str, str]) -> Comparaison:
    df = pd.DataFrame({"Code OCEAN": list(statuts), "Statut": list(statuts.values())})
    return Comparaison(df, pd.DataFrame(),
                       {"Trouvés à un format près": sum(s == FORMAT_DIFFERENT for s in statuts.values())})


class TestPlanteursConformes(unittest.TestCase):
    def test_conformes_dans_tous_les_referentiels(self):
        ra = Verification("RA-P", "RA · planteurs", "", OC_PLANTEURS, Colonne("RA", "x", 1, "c"))
        ft = Verification("FT-P", "FT · planteurs", "", OC_PLANTEURS, Colonne("FT", "x", 1, "c"))
        pl = Verification("RA-B", "RA · plantations", "", OC_PLANTATIONS, Colonne("RA", "x", 1, "c"))
        res = Resultat([ra, ft, pl], pd.DataFrame(), pd.DataFrame(), {
            "RA-P": _comp({"A1": TROUVE, "A2": FORMAT_DIFFERENT, "A3": ABSENT}),
            "FT-P": _comp({"a1 ": TROUVE, "A2": ABSENT, "A3": TROUVE}),
            "RA-B": _comp({"A1-P1": FORMAT_DIFFERENT}),
        })
        r = planteurs_conformes(res)
        self.assertEqual((r.conformes, r.total), (1, 3))        # seul A1 est dans RA et FT
        self.assertEqual(r.par_referentiel, {"RA": (2, 3), "FT": (2, 3)})
        self.assertEqual(r.a_verifier, 2)                       # A2 (RA) + A1-P1 (plantations)


class TestPosteLocal(unittest.TestCase):
    def test_variable_force_le_mode(self):
        from traca.infrastructure import fichiers
        with mock.patch.dict(os.environ, {"TRACA_FICHIERS_POSTE": "0"}):
            self.assertFalse(fichiers.poste_local())
            self.assertEqual(fichiers.fichiers_fairtrade(), [])   # sur le Cloud : rien n'est cherché
        with mock.patch.dict(os.environ, {"TRACA_FICHIERS_POSTE": "1"}):
            self.assertTrue(fichiers.poste_local())


if __name__ == "__main__":
    unittest.main()
