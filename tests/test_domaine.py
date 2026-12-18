"""Tests du domaine (règles métier pures, sans fichier Excel).

Lancement depuis le dossier du projet :  python -m unittest discover -s tests -t .
"""

import unittest

import pandas as pd

from traca.domaine.codes import _code_planteur_de_plantation, cle_code, clean_code, normalize_label
from traca.domaine.controle_registre import (AU_REGISTRE, HORS_REGISTRE, SANS_REGISTRE, hors_registre_par_lot,
                                            lignes_du_producteur, lignes_hors_registre,
                                            planteurs_sans_livraison, verifier_registre)
from traca.domaine.livraisons import prepare_livraison, rapprocher_codes
from traca.domaine.registre import prepare_registre
from traca.domaine.regroupement import (RULE_ALL, RULE_DOMINANT, RULE_RA, controler_planteurs, pick,
                                        regrouper_plantations)
from traca.domaine import suivi_traca as stt


def registre(*lignes):
    """lignes : (code, nom, aire, estimation)."""
    return prepare_registre(pd.DataFrame(lignes, columns=["Code planteur", "Producteur", "Aire total (ha)",
                                                          "Estimation (Kg)"]))


def livraisons(*lignes):
    """lignes : (Farmer_ID, Farm_ID, poids)."""
    df = pd.DataFrame(lignes, columns=["Farmer_ID", "Farm_ID", "Net Weight (KG)"])
    df["Export lot N°/Connaissement"] = "LOT1"
    df["Date of purchase from cooperative"] = "2026-01-15"
    df["Source.Name"] = "fiche.xlsx"
    return prepare_livraison(df)


class Codes(unittest.TestCase):
    def test_clean_code(self):
        self.assertEqual(clean_code("  yeyaft451 "), "YEYAFT451")
        self.assertEqual(clean_code(None), "")
        self.assertEqual(clean_code(float("nan")), "")

    def test_cle_code_ignore_espace_tiret_zero(self):
        cles = {cle_code(c) for c in ("YEYAFT 0451", "yeyaft-451", "YEYAFT451", "YEYAFT00451")}
        self.assertEqual(cles, {"YEYAFT|451"})
        self.assertNotEqual(cle_code("YEYAFT451"), cle_code("YEYAFT4510"))
        # un code plantation saisi comme code planteur n'est pas rapproché d'un autre planteur
        self.assertNotEqual(cle_code("ECA0008-1"), cle_code("ECA0081"))
        self.assertNotEqual(cle_code("SOCA-10-1"), cle_code("SOCA-101"))

    def test_code_planteur_de_plantation(self):
        self.assertEqual(_code_planteur_de_plantation("SOCA-0928-P1"), "SOCA-0928")
        self.assertEqual(_code_planteur_de_plantation("YEYAFT4518 P1-P1"), "YEYAFT4518")
        self.assertEqual(_code_planteur_de_plantation("ECA0008-1"), "ECA0008")
        self.assertEqual(_code_planteur_de_plantation("SOCA-0928"), "SOCA-0928")  # suffixe à 4 chiffres
        self.assertEqual(_code_planteur_de_plantation(""), "")
        self.assertEqual(_code_planteur_de_plantation("YEYAFT 0451-P1"), "YEYAFT 0451")  # espace gardé
        self.assertEqual(_code_planteur_de_plantation("ECAP12"), "ECAP12")

    def test_codes_numeriques(self):
        self.assertEqual(clean_code(123.0), "123")  # entier lu comme réel (colonne avec des vides)
        self.assertEqual(normalize_label(float("nan")), "")
        self.assertEqual(normalize_label(1.0), "1")

    def test_normalize_label(self):
        self.assertEqual(normalize_label("Walou1"), "WALOU 1")
        self.assertEqual(normalize_label("Gbétitapéa-2"), "GBETITAPEA 2")


class Livraisons(unittest.TestCase):
    def test_code_vide_deduit_de_la_plantation(self):
        liv = livraisons(("", "SOCA-0928-P1", 100))
        self.assertEqual(liv.loc[0, "farmer_id"], "SOCA-0928")
        self.assertTrue(liv.loc[0, "code_deduit"])

    def test_ligne_sans_aucun_code_listee_et_retiree(self):
        liv = livraisons(("A1", "A1-P1", 50), ("", "", 120))
        self.assertEqual(len(liv), 1)
        self.assertEqual([s["Poids (kg)"] for s in liv.attrs["sans_code"]], [120.0])

    def test_rapprochement_du_registre(self):
        reg = registre(("YEYAFT451", "KOUASSI", 1.0, 500))
        liv = rapprocher_codes(reg, livraisons(("YEYAFT 0451", "YEYAFT 0451-P1", 80)))
        self.assertEqual(liv.loc[0, "farmer_id"], "YEYAFT451")
        self.assertEqual(liv.loc[0, "farm_id"], "YEYAFT451-P1")
        self.assertEqual(liv.loc[0, "code_rapproche"], "YEYAFT 0451")

    def test_rapprochement_ambigu_ignore(self):
        reg = registre(("AB-12", "X", 1.0, 500), ("AB12", "Y", 1.0, 500))
        liv = rapprocher_codes(reg, livraisons(("AB 12", "", 80)))
        self.assertEqual(liv.loc[0, "farmer_id"], "AB 12")
        self.assertEqual(liv.loc[0, "code_rapproche"], "")


class ControleRegistre(unittest.TestCase):
    def test_livreurs_hors_registre_et_suggestions(self):
        reg = registre(("SOCA-0928", "KONE", 2.0, 1000), ("YEYAFT4518", "TRAORE", 1.0, 500))
        liv = rapprocher_codes(reg, livraisons(("SOCA-0928", "SOCA-0928-P1", 100),
                                              ("ZZZ-9", "SOCA-0928-P2", 40),   # plantation d'un planteur connu
                                              ("YEYAFT45188", "", 30),         # faute de frappe probable
                                              ("INCONNU", "", 20)))
        res = verifier_registre(reg, liv).set_index("Farmer_ID")
        self.assertEqual(res.loc["SOCA-0928", "Au registre"], AU_REGISTRE)
        self.assertEqual(res.loc["ZZZ-9", "Au registre"], HORS_REGISTRE)
        self.assertEqual(res.loc["ZZZ-9", "Code registre suggéré"], "SOCA-0928")
        self.assertEqual(res.loc["YEYAFT45188", "Code registre suggéré"], "YEYAFT4518")
        self.assertEqual(res.loc["INCONNU", "Au registre"], HORS_REGISTRE)
        self.assertEqual(res.loc["INCONNU", "Code registre suggéré"], "")

    def test_sans_registre(self):
        res = verifier_registre(registre(), livraisons(("A1", "", 10)))
        self.assertEqual(res["Au registre"].tolist(), [SANS_REGISTRE])


    def test_hors_registre_par_lot(self):
        reg = registre(("A1", "KONE", 1.0, 500))
        liv = livraisons(("A1", "", 300), ("B9", "", 100), ("B9", "", 100))
        res = hors_registre_par_lot(reg, liv)
        self.assertEqual(res.loc[0, "Producteurs"], 2)
        self.assertEqual(res.loc[0, "Producteurs hors registre"], 1)
        self.assertEqual(res.loc[0, "Poids hors registre (kg)"], 200)
        self.assertAlmostEqual(res.loc[0, "Part hors registre"], 0.4)
        self.assertTrue(hors_registre_par_lot(registre(), liv).empty)

    def test_lignes_du_producteur(self):
        reg = registre(("YEYAFT451", "KOUASSI", 1.0, 500))
        liv = rapprocher_codes(reg, livraisons(("YEYAFT 0451", "", 80), ("YEYAFT451", "", 20), ("B9", "", 5)))
        res = verifier_registre(reg, liv)
        code = res.loc[res["Au registre"] == AU_REGISTRE, "Farmer_ID"].iloc[0]
        self.assertEqual(lignes_du_producteur(liv, code)["Poids (kg)"].sum(), 100)
        self.assertEqual(lignes_du_producteur(liv, "B9")["Poids (kg)"].tolist(), [5])


    def test_lignes_hors_registre(self):
        reg = registre(("A1", "KONE", 1.0, 500))
        liv = livraisons(("A1", "", 300), ("B9", "B9-P1", 100), ("C3", "", 40), ("B9", "", 60))
        res = lignes_hors_registre(reg, liv)
        self.assertEqual(res["Farmer_ID"].tolist(), ["B9", "B9", "C3"])
        self.assertEqual(res["Poids (kg)"].sum(), 200)
        self.assertTrue(lignes_hors_registre(registre(), liv).empty)


    def test_planteurs_sans_livraison(self):
        reg = registre(("YEYAFT451", "KOUASSI", 1.0, 500), ("A2", "KONE", 2.0, 1200), ("A3", "TRAORE", 1.0, 300))
        liv = rapprocher_codes(reg, livraisons(("YEYAFT 0451", "", 80), ("B9", "", 5)))  # code rapproché
        res = planteurs_sans_livraison(reg, liv)
        self.assertEqual(res["Code planteur"].tolist(), ["A2", "A3"])  # plus grosse estimation d'abord
        self.assertEqual(len(planteurs_sans_livraison(reg, livraisons())), 3)
        self.assertTrue(planteurs_sans_livraison(registre(), liv).empty)


class SuiviTraca(unittest.TestCase):
    def _obs(self, reg, liv):
        t = stt.build(reg, liv)["table"]
        return dict(zip(t["_cle"], t["OBSERVATION"]))

    def test_observations(self):
        reg = registre(("A1", "KONE", 1.0, 500), ("A2", "TRAORE", 1.0, 500), ("A3", "KOFFI", 1.0, 1000),
                       ("A4", "YAO", None, None), ("A5", "BAMBA", 1.0, 1000))
        liv = rapprocher_codes(reg, livraisons(("A1", "A1-P1", 100), ("B9", "", 50), ("A3", "", 700),
                                               ("A4", "A4-P1", 900), ("A5", "A9-P1", 10)))
        obs = self._obs(reg, liv)
        self.assertEqual(obs["A1"], "")                   # 100 / 500 = 20 %
        self.assertEqual(obs["A2"], stt.OBS_AUCUNE)
        self.assertEqual(obs["A3"], stt.OBS_ALERTE)       # 700 / 1000 = 70 % : seuil atteint ; Farm_ID vide : cohérent
        self.assertEqual(obs["A4"], stt.OBS_SANS_EST)
        self.assertEqual(obs["A5"], stt.OBS_INCOH)
        self.assertNotIn("B9", obs)                       # hors registre : seulement si « ajouter »

    def test_alerte_et_depassement(self):
        # Alerte de 70 % à 100 % compris ; Dépassement seulement au-delà de 100 %
        reg = registre(("A1", "KONE", 1.0, 1000), ("A2", "TRAORE", 1.0, 1000), ("A3", "KOFFI", 1.0, 1000),
                       ("A4", "YAO", 1.0, 1000))
        obs = self._obs(reg, livraisons(("A1", "", 699), ("A2", "", 750), ("A3", "", 1000), ("A4", "", 1001)))
        self.assertEqual(obs["A1"], "")
        self.assertEqual(obs["A2"], stt.OBS_ALERTE)
        self.assertEqual(obs["A3"], stt.OBS_ALERTE)       # 100 % : tout livré, pas de dépassement
        self.assertEqual(obs["A4"], stt.OBS_DEP)
        self.assertEqual(stt.OBS_ALERTE, "Alerte ≥ 70 %")

    def test_estimation_du_registre(self):
        # Estimation (Kg) du registre utilisée même sans rendement moyen
        t = stt.build(registre(("A1", "KONE", 2.0, 1000)), livraisons(("A1", "A1-P1", 900)))["table"]
        self.assertEqual(t.loc[0, "Estimation (Kg)"], 1000)
        self.assertAlmostEqual(t.loc[0, "% LIV"], 0.9)

    def test_sans_livraison(self):
        t = stt.build(registre(("A1", "KONE", 1.0, 500)), livraisons())["table"]
        self.assertEqual(t["OBSERVATION"].tolist(), [stt.OBS_AUCUNE])


class Regroupement(unittest.TestCase):
    def test_pick(self):
        paires = [("A", 1.0), ("B", 3.0), ("A", 1.0)]
        self.assertEqual(pick(paires, RULE_DOMINANT), "B")
        self.assertEqual(pick(paires, RULE_ALL), "A / B")
        self.assertEqual(pick([("FT", 5.0), ("RA", 1.0)], RULE_RA), "FT/RA")
        self.assertIsNone(pick([(None, 1.0), ("", 2.0)], RULE_DOMINANT))

    def test_regrouper_et_controler(self):
        plantations = [
            (2, {"producer": "P1", "plantation": "P1-1", "area": 1.5, "estimation": 600, "section": "S1"}),
            (3, {"producer": " p1", "plantation": "P1-2", "area": "0,5", "estimation": 200, "section": "S2"}),
            (4, {"producer": "P2", "plantation": "P2-1", "area": 1, "estimation": 400, "section": "S1"}),
            (5, {"producer": "", "plantation": "X-1", "area": 1, "estimation": 1}),
        ]
        reg = regrouper_plantations(plantations)
        self.assertEqual(reg.nb_plantations, 3)
        self.assertEqual(reg.synthese["P1"]["area"], 2.0)
        self.assertEqual(reg.synthese["P1"]["section"], "S1")  # surface dominante
        self.assertEqual(reg.synthese["P1"]["yield"], 400.0)
        types = [a[0] for a in reg.anomalies]
        self.assertIn("Plantation sans code producteur", types)
        self.assertIn("Code producteur avec espaces/minuscules (corrigé)", types)

        anomalies = controler_planteurs([(2, "P1", "KONE"), (3, "P3", "SANS")], reg)
        self.assertIn(("Planteur sans plantation", "P3", "SANS", "ligne 3"), anomalies)
        self.assertIn(("Producteur absent de « par planteur »", "P2", "1 plantation(s)", ""), anomalies)


if __name__ == "__main__":
    unittest.main()
