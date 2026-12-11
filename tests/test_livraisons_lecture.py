"""Lecture des fichiers de livraison : dates, poids, codes numériques, feuilles, fichiers écartés."""

import io
import unittest

import openpyxl
import pandas as pd

from traca.domaine.codes import plantation_incoherente
from traca.domaine.livraisons import dates, nombres, prepare_livraison, rapprocher_codes
from traca.domaine.registre import prepare_registre
from traca.infrastructure.excel.lecture import default_registre_sheet, load_livraison_files

ENTETE = ["Farmer_ID", "Farm_ID", "Net Weight (KG)", "Export lot N°/Connaissement", "Date of purchase from cooperative"]


def _classeur(*feuilles) -> bytes:
    """feuilles : (titre, lignes) ; la 1re ligne est l'en-tête."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for titre, lignes in feuilles:
        ws = wb.create_sheet(titre)
        for ligne in lignes:
            ws.append(list(ligne))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class Valeurs(unittest.TestCase):
    def test_dates(self):
        d = dates(pd.Series(["05/11/2025", "25/11/2025", "2025-11-05", 46273, None, "n'importe quoi"]))
        self.assertEqual(list(d[:4]), [pd.Timestamp("2025-11-05"), pd.Timestamp("2025-11-25"),
                                       pd.Timestamp("2025-11-05"), pd.Timestamp("2026-09-08")])
        self.assertTrue(d[4:].isna().all())

    def test_poids_a_la_francaise(self):
        self.assertEqual(nombres(pd.Series(["1 234,5", "850,5", 12, "1\u00a0000"])).tolist(),
                         [1234.5, 850.5, 12.0, 1000.0])
        liv = prepare_livraison(pd.DataFrame({"Farmer_ID": ["A1"], "Net Weight (KG)": ["douze"]}))
        self.assertEqual(liv.loc[0, "poids_illisible"], "douze")  # signalé, pas perdu en silence

    def test_codes_et_lots_numeriques(self):
        df = pd.DataFrame({"Farmer_ID": [123, None, 456.0], "Farm_ID": [None, "123-P1", None],
                           "Net Weight (KG)": [10, 20, 30], "Export lot N°/Connaissement": [3062.0, None, 3062]},
                          dtype=object)
        liv = prepare_livraison(df)
        self.assertEqual(liv["farmer_id"].tolist(), ["123", "123", "456"])
        self.assertEqual(liv["lot"].dropna().unique().tolist(), ["3062"])

    def test_rapprochement_ne_fusionne_pas_les_blocs(self):
        reg = prepare_registre(pd.DataFrame({"Code planteur": ["ECA0081", "YEYAFT0451"]}))
        liv = prepare_livraison(pd.DataFrame({"Farmer_ID": ["ECA0008-1", "YEYAFT 0451", None],
                                              "Farm_ID": ["", "", "YEYAFT 0451-P1"],
                                              "Net Weight (KG)": [1, 2, 3]}))
        liv = rapprocher_codes(reg, liv)
        self.assertEqual(liv["farmer_id"].tolist(), ["ECA0008-1", "YEYAFT0451", "YEYAFT0451"])

    def test_plantation_incoherente(self):
        self.assertFalse(plantation_incoherente("", "A1"))
        self.assertFalse(plantation_incoherente("A1-P1", "A1"))
        self.assertFalse(plantation_incoherente("YEYAFT 0451-P1", "YEYAFT0451"))
        self.assertTrue(plantation_incoherente("A9-P1", "A1"))


class Fichiers(unittest.TestCase):
    def test_toutes_les_feuilles_et_entete_decale(self):
        f = _classeur(("L1", [ENTETE, ("A1", "A1-P1", 300, "L1", "08/09/2026")]),
                      ("L2", [("FICHE DE LIVRAISON",), ENTETE, ("A2", "A2-P1", 200, "L2", "09/09/2026")]),
                      ("Notes", [("rien",)]))
        liv = load_livraison_files([("lots.xlsx", f)])
        self.assertEqual(liv["poids"].sum(), 500)
        self.assertEqual(sorted(liv["lot"]), ["L1", "L2"])

    def test_fichiers_ecartes_sans_bloquer(self):
        bon = _classeur(("L1", [ENTETE, ("A1", "A1-P1", 300, "L1", "08/09/2026")]))
        export_appli = _classeur(("Livraison", [ENTETE + ["Au registre", "Contrôle"],
                                                ("A1", "A1-P1", 300, "L1", "08/09/2026", "Oui", "")]))
        hors_registre = _classeur(("Producteurs", [("Farmer_ID", "Poids livré (kg)", "Lots"), ("A1", 300, 1)]))
        liv = load_livraison_files([("bon.xlsx", bon), ("Livraison.xlsx", export_appli),
                                    ("Hors_registre.xlsx", hors_registre), ("abime.xlsx", b"pas un zip")])
        self.assertEqual(liv["poids"].sum(), 300)
        self.assertEqual(len(liv.attrs["ignores"]), 3)
        self.assertTrue(any("abime.xlsx (illisible" in i for i in liv.attrs["ignores"]))

    def test_feuille_registre_par_defaut(self):
        self.assertEqual(default_registre_sheet(["par plantation 25-26", "par planteur 25-26"]), "par planteur 25-26")
        self.assertEqual(default_registre_sheet(["Per farm", "Per farmer "]), "Per farmer ")


if __name__ == "__main__":
    unittest.main()
