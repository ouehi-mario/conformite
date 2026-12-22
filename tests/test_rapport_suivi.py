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
    """lignes : (Farmer_ID, Farm_ID, poids, lot, date[, sacs])."""
    lignes = [l if len(l) == 6 else (*l, None) for l in lignes]
    return prepare_livraison(pd.DataFrame(lignes, columns=[
        "Farmer_ID", "Farm_ID", "Net Weight (KG)", "Export lot N°/Connaissement",
        "Date of purchase from cooperative", "Nb Sacs"]).assign(**{"Source.Name": "fiche.xlsx"}))


REG = registre(("A1", "KONE", 1.0, 1000), ("A2", "TRAORE", 1.0, 1000), ("A3", "KOFFI", 1.0, 1000),
               ("A4", "YAO", 1.0, 1000), ("A5", "BAMBA", 1.0, None))
LIV = livraisons(("A1", "A1-P1", 400, "1002", "2026-02-10", 6),   # A1 : 400 + 350 = 75 % (alerte)
                 ("A1", "A1-P1", 350, "1001", "2026-01-05", 4),
                 ("A2", "A2-P1", 1000, "1001", "2026-01-06", 5),  # A2 : 100 % pile (alerte, pas dépassement)
                 ("A3", "A3-P1", 600, "1001", "2026-01-07", 7),   # A3 : 600 + 650 = 125 % (dépassement)
                 ("A3", "A3-P1", 650, "1002", "2026-02-11", 8),
                 ("A4", "A4-P1", 300, "1001", "2026-01-08", 3),   # A4 : 30 % (rien)
                 ("A5", "A5-P1", 200, "1001", "2026-01-09", 1),   # A5 : sans estimation
                 ("b9 ", "B9-P1", 120, "1001", "2026-01-10", 2),  # hors registre, 2 lots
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

    def test_nombre_de_livraisons(self):
        r = rapport()
        a = r.alerte.drop_duplicates("Code planteur").set_index("Code planteur")[rs.NB_LIVRAISONS]
        self.assertEqual(a.to_dict(), {"A2": 1, "A1": 2})                       # lots livrés par producteur
        self.assertEqual(set(r.depassement[rs.NB_LIVRAISONS]), {2})
        h = r.hors_registre.drop_duplicates("Code planteur livré").set_index("Code planteur livré")
        self.assertEqual(h[rs.NB_LIVRAISONS].to_dict(), {"b9": 2, "C7": 1})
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

    def test_synthese_par_lot(self):
        lots = rapport().lots
        self.assertEqual(list(lots.columns), rs.COLS_LOTS)
        # lots dans l'ordre des dates ; dans un lot : dépassement, alerte, hors registre
        self.assertEqual(list(zip(lots["N° lot"], lots["Observation"])), [
            ("1001", rs.OBS_DEPASSEMENT), ("1001", rs.OBS_ALERTE), ("1001", rs.OBS_HORS),
            ("1002", rs.OBS_DEPASSEMENT), ("1002", rs.OBS_ALERTE), ("1002", rs.OBS_HORS)])
        l1 = lots[lots["N° lot"] == "1001"].set_index("Observation")
        self.assertEqual(l1.at[rs.OBS_ALERTE, "Producteurs"], 2)              # A1 (350) et A2 (1000)
        self.assertEqual(l1.at[rs.OBS_ALERTE, "Volume concerné (kg)"], 1350)
        self.assertEqual(l1.at[rs.OBS_DEPASSEMENT, "Volume concerné (kg)"], 600)
        self.assertEqual(l1.at[rs.OBS_HORS, "Volume concerné (kg)"], 120)
        self.assertEqual(set(l1["Volume total du lot (kg)"]), {350 + 1000 + 600 + 300 + 200 + 120})
        self.assertEqual(set(l1["Date du lot"]), {pd.Timestamp("2026-01-05")})
        self.assertEqual(l1.at[rs.OBS_ALERTE, "Nb sacs concernés"], 9)        # 4 + 5 sacs
        self.assertEqual(set(l1["Nb sacs du lot"]), {4 + 5 + 7 + 2 + 3 + 1})
        l2 = lots[lots["N° lot"] == "1002"].set_index("Observation")
        self.assertEqual(l2.at[rs.OBS_HORS, "Producteurs"], 2)                # b9 et C7
        self.assertEqual(l2.at[rs.OBS_HORS, "Volume concerné (kg)"], 130)
        self.assertTrue(pd.isna(l2.at[rs.OBS_HORS, "Nb sacs concernés"]))     # sacs non renseignés
        self.assertTrue(rapport(liv=livraisons()).lots.empty)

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
        for texte in (rb"Synth\350se par lot \(2 lots", rb"Alerte \(70 % \340 100 %\)", b"Rapport de suivi de tra", b"CAFUC 26-27", b"CI_CAFUC_RA_26-27.xlsx", b"KONE", b"KOFFI",
                      b"1001", b"125,0 %", b"75,0 %", b"b9", b"B9-P1, B9-P2", b"18/12/2026"):
            self.assertIn(texte, data, texte)
        self.assertNotIn(b"YAO", data)          # 30 % : ni alerte ni dépassement
        self.assertIn(b"page 1 / 2", data)
        self.assertIn(b"page 2 / 2", data)

    def test_logo(self):
        from traca.application.suivi_traca import LOGO
        self.assertTrue(LOGO.is_file())
        r = rapport()
        avec = pdf.rendre(r, [], dt.datetime(2026, 12, 18), compresser=False, logo=LOGO)
        self.assertIn(b"/Subtype /Image", avec)
        sans = pdf.rendre(r, [], dt.datetime(2026, 12, 18), compresser=False, logo=LOGO.with_name("absent.png"))
        self.assertNotIn(b"/Subtype /Image", sans)   # fichier absent : rapport sans logo, sans erreur

    @staticmethod
    def _pages(data: bytes) -> int:
        import re
        return max(int(n) for n in re.findall(rb"/Count (\d+)", data))

    def test_listes_completes(self):
        # 60 producteurs en dépassement, 60 en alerte, 40 hors registre, livrés sur 3 lots chacun :
        # tous figurent dans le rapport, sans liste coupée ; le rapport tient sur plusieurs pages
        reg = registre(*[(f"D{i:03d}", f"NOM D{i}", 1.0, 1000) for i in range(60)],
                       *[(f"A{i:03d}", f"NOM A{i}", 1.0, 1000) for i in range(60)])
        lignes = []
        for i in range(60):
            for k in range(3):
                lot = f"SC081908-2026-2-{(i + k) % 12:02d}"
                lignes.append((f"D{i:03d}", f"D{i:03d}-P1", 400, lot, f"2026-11-{1 + (i + k) % 28:02d}", 6))
                lignes.append((f"A{i:03d}", f"A{i:03d}-P1", 250 + i % 10, lot, f"2026-11-{1 + (i + k) % 28:02d}", 4))
        lignes += [(f"H{i:03d}", f"H{i:03d}-P1", 100 + i, f"SC081908-2026-2-{i % 12:02d}", "2026-11-15", 2)
                   for i in range(40)]
        r = rapport(reg=reg, liv=livraisons(*lignes))
        self.assertEqual((r.synthese["depassement_producteurs"], r.synthese["alerte_producteurs"],
                          r.synthese["hors_producteurs"]), (60, 60, 40))
        data = pdf.rendre(r, [("Registre", "registre.xlsx")], dt.datetime(2026, 12, 20), compresser=False)
        self.assertNotIn(b"autres producteurs", data)     # aucune liste n'est coupée
        for code in (b"D000", b"D059", b"A000", b"A059", b"H000", b"H039"):
            self.assertIn(code, data, code)
        n = self._pages(data)
        self.assertGreater(n, 3)
        self.assertIn(f"page {n} / {n}".encode(), data)

    def test_petit_rapport(self):
        data = pdf.rendre(rapport(), [], dt.datetime(2026, 12, 20), compresser=False)
        self.assertLessEqual(self._pages(data), 3)
        self.assertNotIn(b"autres producteurs", data)     # rien n'est coupé

    def test_pdf_vide_et_caracteres(self):
        r = rapport(reg=registre(), liv=livraisons())
        r.titre = "Coop <A&B> ≥ 70 % → test"
        data = pdf.rendre(r, [], dt.datetime(2026, 12, 18), compresser=False)
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertIn(b"Registre non charg", data)


if __name__ == "__main__":
    unittest.main()
