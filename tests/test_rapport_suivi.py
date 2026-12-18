"""Tests du rapport de suivi de traçabilité (listes et PDF)."""

import datetime as dt
import unittest

import pandas as pd

from traca.domaine import rapport_suivi as rs
from traca.domaine import suivi_traca as stt
from traca.domaine.livraisons import prepare_livraison
from traca.domaine.registre import prepare_registre
from traca.infrastructure.pdf import rapport_suivi as pdf


def registre(*lignes):
    """lignes : (code, nom, aire, estimation)."""
    return prepare_registre(pd.DataFrame(lignes, columns=["Code planteur", "Producteur", "Aire total (ha)",
                                                          "Estimation (Kg)"]))


def livraisons(*lignes):
    """lignes : (Farmer_ID, Farm_ID, poids, lot, date)."""
    return prepare_livraison(pd.DataFrame(lignes, columns=[
        "Farmer_ID", "Farm_ID", "Net Weight (KG)", "Export lot N°/Connaissement",
        "Date of purchase from cooperative"]).assign(**{"Source.Name": "fiche.xlsx"}))


REG = registre(("A1", "KONE", 1.0, 1000), ("A2", "TRAORE", 1.0, 1000), ("A3", "KOFFI", 1.0, 1000),
               ("A4", "YAO", 1.0, 1000), ("A5", "BAMBA", 1.0, None))
LIV = livraisons(("A1", "A1-P1", 400, "1002", "2026-02-10"),   # A1 : 400 + 350 = 75 % (alerte)
                 ("A1", "A1-P1", 350, "1001", "2026-01-05"),
                 ("A2", "A2-P1", 1000, "1001", "2026-01-06"),  # A2 : 100 % pile (alerte, pas dépassement)
                 ("A3", "A3-P1", 600, "1001", "2026-01-07"),   # A3 : 600 + 650 = 125 % (dépassement)
                 ("A3", "A3-P1", 650, "1002", "2026-02-11"),
                 ("A4", "A4-P1", 300, "1001", "2026-01-08"),   # A4 : 30 % (rien)
                 ("A5", "A5-P1", 200, "1001", "2026-01-09"),   # A5 : sans estimation
                 ("b9 ", "B9-P1", 120, "1001", "2026-01-10"),  # hors registre, 2 lots
                 ("B9", "B9-P2", 80, "1002", "2026-02-12"),
                 ("C7", "", 50, "1002", "2026-02-13"))         # hors registre


def rapport(reg=REG, liv=LIV, ajouter=True, suggestions=None):
    res = stt.build(reg, liv, ajouter_manquants=ajouter)
    return rs.construire(res["table"], res["lots"], reg, liv, "SUIVI LIVRAISON (RA) CAFUC 26-27", suggestions)


class Listes(unittest.TestCase):
    def test_alerte(self):
        a = rapport().alerte
        self.assertEqual(list(dict.fromkeys(a["Code planteur"])), ["A2", "A1"])  # du plus fort % LIV au plus faible
        a1 = a[a["Code planteur"] == "A1"]
        self.assertEqual(a1["N° lot"].tolist(), ["1001", "1002"])               # lots dans l'ordre des dates
        self.assertEqual(a1["Volume livré (kg)"].tolist(), [350, 400])
        self.assertEqual(a1["Date de livraison"].tolist(), [pd.Timestamp("2026-01-05"), pd.Timestamp("2026-02-10")])
        self.assertEqual(set(a1["Livré total (kg)"]), {750})
        self.assertEqual(set(a1["Estimation (kg)"]), {1000})
        self.assertAlmostEqual(a1["% LIV"].iloc[0], 0.75)
        self.assertEqual(set(a1[rs.RESTE]), {250})
        self.assertEqual(a1["Nom"].iloc[0], "KONE")

    def test_depassement(self):
        d = rapport().depassement
        self.assertEqual(set(d["Code planteur"]), {"A3"})
        self.assertEqual(d["N° lot"].tolist(), ["1001", "1002"])
        self.assertEqual(d["Volume livré (kg)"].tolist(), [600, 650])
        self.assertEqual(set(d[rs.EXCEDENT]), {250})

    def test_hors_registre(self):
        h = rapport(suggestions={"C7": "A1"}).hors_registre
        self.assertEqual(h["Code planteur livré"].tolist(), ["b9", "b9", "C7"])  # plus gros volume d'abord
        self.assertEqual(h["N° lot"].tolist(), ["1001", "1002", "1002"])
        self.assertEqual(h["Volume livré (kg)"].tolist(), [120, 80, 50])
        self.assertEqual(h["Livré total (kg)"].tolist(), [200, 200, 50])
        self.assertEqual(h["Code(s) plantation"].iloc[0], "B9-P1, B9-P2")
        self.assertEqual(h["Code registre suggéré"].tolist(), ["", "", "A1"])
        # même liste que le suivi affiche ou non les producteurs hors registre
        self.assertTrue(h.equals(rapport(ajouter=False, suggestions={"C7": "A1"}).hors_registre))

    def test_synthese(self):
        s = rapport().synthese
        self.assertEqual((s["alerte_producteurs"], s["alerte_volume"]), (2, 1750))
        self.assertEqual((s["depassement_producteurs"], s["depassement_excedent"]), (1, 250))
        self.assertEqual((s["hors_producteurs"], s["hors_volume"]), (2, 250))
        self.assertEqual(s["sans_estimation"], 1)
        self.assertEqual(s["producteurs_livreurs"], 7)
        self.assertEqual(s["volume_livre"], 3750)
        self.assertEqual(s["lots"], 2)
        self.assertEqual(s["periode"], (pd.Timestamp("2026-01-05"), pd.Timestamp("2026-02-13")))
        self.assertAlmostEqual(s["taux_global"], 3500 / 4000)

    def test_sans_registre(self):
        r = rapport(reg=registre())
        self.assertFalse(r.registre_charge)
        self.assertTrue(r.alerte.empty and r.depassement.empty and r.hors_registre.empty)

    def test_sans_livraison(self):
        r = rapport(liv=livraisons())
        self.assertTrue(r.alerte.empty and r.depassement.empty and r.hors_registre.empty)
        self.assertEqual(r.synthese["volume_livre"], 0)


class Pdf(unittest.TestCase):
    def test_pdf(self):
        data = pdf.rendre(rapport(suggestions={"C7": "A1"}), [("Registre", "CI_CAFUC_RA_26-27.xlsx")],
                          dt.datetime(2026, 12, 18, 10, 30), compresser=False)
        self.assertTrue(data.startswith(b"%PDF"))
        for texte in (b"Rapport de suivi de tra", b"CAFUC 26-27", b"CI_CAFUC_RA_26-27.xlsx", b"KONE", b"KOFFI",
                      b"1001", b"125,0 %", b"75,0 %", b"b9", b"B9-P1, B9-P2", b"18/12/2026"):
            self.assertIn(texte, data, texte)
        self.assertNotIn(b"YAO", data)          # 30 % : ni alerte ni dépassement

    def test_logo(self):
        from traca.application.suivi_traca import LOGO
        self.assertTrue(LOGO.is_file())
        r = rapport()
        avec = pdf.rendre(r, [], dt.datetime(2026, 12, 18), compresser=False, logo=LOGO)
        self.assertIn(b"/Subtype /Image", avec)
        sans = pdf.rendre(r, [], dt.datetime(2026, 12, 18), compresser=False, logo=LOGO.with_name("absent.png"))
        self.assertNotIn(b"/Subtype /Image", sans)   # fichier absent : rapport sans logo, sans erreur

    def test_pdf_vide_et_caracteres(self):
        r = rapport(reg=registre(), liv=livraisons())
        r.titre = "Coop <A&B> ≥ 70 % → test"
        data = pdf.rendre(r, [], dt.datetime(2026, 12, 18), compresser=False)
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertIn(b"Registre non charg", data)


if __name__ == "__main__":
    unittest.main()
