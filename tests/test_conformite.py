import unittest

import pandas as pd

from traca.domaine.conformite import (D_P1, D_SEUL, A_ABSENT, A_DOUBLON, A_FORMAT, A_REF_SEUL, A_SUSPECT, ABSENT,
                                      FORMAT_DIFFERENT, TROUVE, cle_exacte, cle_format, comparer,
                                      codes_absents, comparer_nombres, planteurs_absents)
from traca.infrastructure.excel.conformite import trouver_colonne, trouver_onglet


def _s(valeurs, debut=2):
    return pd.Series(valeurs, index=range(debut, debut + len(valeurs)), dtype=object)


class TestNormalisation(unittest.TestCase):
    def test_cles(self):
        self.assertEqual(cle_exacte(" eca0001 "), "ECA0001")
        self.assertEqual(cle_format("ECA 0001"), cle_format("eca-1"))
        self.assertNotEqual(cle_format("ECA0001-11"), cle_format("ECA0011-1"))
        self.assertEqual(cle_exacte(None), "")


class TestAccents(unittest.TestCase):
    def test_accent_a_un_format_pres(self):
        self.assertEqual(cle_format("SOL-TAÏ-0002 P1"), cle_format("SOL-TAI-0002-P1"))
        c = comparer(_s(["SOL-TAI-0002-P1"]), _s(["SOL-TAÏ-0002 P1"]))
        self.assertEqual(c.statuts["Statut"].tolist(), [FORMAT_DIFFERENT])   # trouvé, à vérifier
        self.assertAlmostEqual(c.synthese["Taux de conformité"], 1.0)


class TestPlantationUnique(unittest.TestCase):
    def test_p1_egal_p_si_une_seule_plantation(self):
        ocean = _s(["P1-UPAS-BI-003", "P1-UPAS-BI-004", "P2-UPAS-BI-004", "P1-UPAS-BI-005"])
        oc_par = _s(["UPAS-BI-003", "UPAS-BI-004", "UPAS-BI-004", "UPAS-BI-005"])
        ref = _s(["P-UPAS-BI-003", "P-UPAS-BI-004", "P1-UPAS-BI-005", "P2-UPAS-BI-005"])
        ref_par = _s(["UPAS-BI-003", "UPAS-BI-004", "UPAS-BI-005", "UPAS-BI-005"])
        c = comparer(ocean, ref, oc_par, ref_par)
        st = dict(zip(c.statuts["Code OCEAN"], c.statuts["Statut"]))
        # 003 : une plantation de chaque côté → rapproché ; 004 : deux plantations OCEAN → absentes
        self.assertEqual(st, {"P1-UPAS-BI-003": FORMAT_DIFFERENT, "P1-UPAS-BI-004": ABSENT,
                              "P2-UPAS-BI-004": ABSENT, "P1-UPAS-BI-005": TROUVE})
        a = c.anomalies[c.anomalies["Type d'anomalie"] == A_FORMAT]
        self.assertEqual(a["Détail"].tolist(), [D_P1])
        self.assertNotIn("P-UPAS-BI-003", c.anomalies.loc[c.anomalies["Type d'anomalie"] == A_REF_SEUL, "Code"].tolist())

    def test_sans_planteurs_pas_de_rapprochement(self):
        c = comparer(_s(["P1-UPAS-BI-003"]), _s(["P-UPAS-BI-003"]))
        self.assertEqual(c.statuts["Statut"].tolist(), [ABSENT])

    def test_autre_planteur_pas_rapproche(self):
        c = comparer(_s(["P1-X-1"]), _s(["P-X-1"]), _s(["A"]), _s(["B"]))
        self.assertEqual(c.statuts["Statut"].tolist(), [ABSENT])


class TestCodePlanteurSeul(unittest.TestCase):
    def test_x_p1_egal_x_si_une_seule_plantation(self):
        # OCEAN : AT_0002 (1 plantation), AT_0003 (2), TH2_0001 « _ » sans numéro, CL-0025 rangée sous CL-0026
        ocean = _s(["AT_0002 _P1", "AT_0003 _P1", "AT_0003 _P2", "TH2_0001 _", "CL-0025 _P1", "AT_0009 _P1"])
        oc_par = _s(["AT_0002", "AT_0003", "AT_0003", "TH2_0001", "CL-0026", "AT_0009"])
        # RA : code du planteur seul pour une plantation unique ; AT_0009 a deux unités dans le RA
        ref = _s(["AT_0002 ", "AT_0003 P1", "AT_0003 P2", "TH2_0001", "CL_0025", "AT_0009", "AT_0009 P2"])
        ref_par = _s(["AT_0002", "AT_0003", "AT_0003", "TH2_0001", "CL_0025", "AT_0009", "AT_0009"])
        c = comparer(ocean, ref, oc_par, ref_par)
        st = dict(zip(c.statuts["Code OCEAN"], c.statuts["Statut"]))
        self.assertEqual(st, {"AT_0002 _P1": FORMAT_DIFFERENT, "AT_0003 _P1": FORMAT_DIFFERENT,
                              "AT_0003 _P2": FORMAT_DIFFERENT, "TH2_0001 _": FORMAT_DIFFERENT,
                              "CL-0025 _P1": FORMAT_DIFFERENT, "AT_0009 _P1": ABSENT})
        fmt = c.anomalies[c.anomalies["Type d'anomalie"] == A_FORMAT]
        details = dict(zip(fmt["Code"], fmt["Détail"]))
        self.assertEqual(details["AT_0002 _P1"], D_SEUL)
        self.assertNotEqual(details["TH2_0001 _"], D_SEUL)   # déjà retrouvé à un format près (TH|2|1)
        self.assertNotEqual(details["AT_0003 _P1"], D_SEUL)    # P1 / P2 de chaque côté : format près

    def test_sans_planteurs_pas_de_rapprochement(self):
        c = comparer(_s(["AT_0002 _P1"]), _s(["AT_0002"]))
        self.assertEqual(c.statuts["Statut"].tolist(), [ABSENT])


class TestComparer(unittest.TestCase):
    def test_statuts_et_anomalies(self):
        ocean = _s(["ECA0001", "eca0002 ", "ECA 0003", "ECA0009", "ECA0001"])
        ref = _s(["ECA0001", "ECA0002", "ECA0003", "ECA0004", "ECA0004"], debut=4)
        c = comparer(ocean, ref)
        st = dict(zip(c.statuts["Code OCEAN"], c.statuts["Statut"]))
        self.assertEqual(st, {"ECA0001": TROUVE, "eca0002 ": TROUVE, "ECA 0003": FORMAT_DIFFERENT, "ECA0009": ABSENT})
        types = c.anomalies["Type d'anomalie"].tolist()
        self.assertEqual(types.count(A_ABSENT), 1)
        self.assertEqual(types.count(A_FORMAT), 1)
        self.assertEqual(types.count(A_REF_SEUL), 1)  # ECA0004 ; ECA0003 est apparié à un format près
        dbl = c.anomalies[c.anomalies["Type d'anomalie"] == A_DOUBLON]
        self.assertEqual(set(zip(dbl["Côté"], dbl["Lignes OCEAN"], dbl["Lignes référentiel"])),
                         {("OCEAN", "2, 6", ""), ("Référentiel", "", "7, 8")})
        sus = c.anomalies[c.anomalies["Type d'anomalie"] == A_SUSPECT]
        self.assertEqual(sorted(sus["Code"]), ["ECA 0003", "eca0002 "])
        self.assertEqual(c.synthese["Codes OCEAN distincts"], 4)
        # « Trouvé à un format près » compte comme trouvé (à vérifier) : 3 trouvés sur 4
        self.assertEqual((c.synthese["Trouvés"], c.synthese["Trouvés exactement"],
                          c.synthese["Trouvés à un format près"]), (3, 2, 1))
        self.assertAlmostEqual(c.synthese["Taux de conformité"], 0.75)

    def test_non_disponible_suspect(self):
        c = comparer(_s(["ECA0001"]), _s(["Non disponible", "Non disponible"]))
        self.assertEqual(c.synthese["Absents du référentiel"], 1)
        self.assertEqual(c.synthese["Valeurs vides ou suspectes référentiel"], 2)

    def test_planteurs_absents(self):
        pl = pd.DataFrame({"Farmer Code": ["ECA1", "ECA2", "ECA3"], "Nom": ["A", "B", "C"]},
                          index=pd.RangeIndex(2, 5, name="Ligne"))
        ra = comparer(pl["Farmer Code"], _s(["ECA1"]))
        ft = comparer(pl["Farmer Code"], _s(["ECA1", "ECA2"]))
        out = planteurs_absents(pl, "Farmer Code", {"RA": codes_absents(ra), "FT": codes_absents(ft)},
                                _s(["ECA1", "ECA2", "ECA2"]))
        self.assertEqual(out.to_dict("records"), [  # ECA2 n'est absent que du RA : exclu
            {"Ligne OCEAN": 4, "Farmer Code": "ECA3", "Nom": "C", "Absent de": "RA et FT",
             "Plantations dans OCEAN": 0}])

    def test_nombres(self):
        e = comparer_nombres(_s(["ECA1", "ECA1", "ECA2"]), _s(["ECA1", "ECA1", "ECA2", "ECA2", "ECA3"]))
        self.assertEqual(e.to_dict("records"), [
            {"Code planteur": "ECA2", "Plantations OCEAN": 1, "Unités référentiel": 2, "Écart": -1},
            {"Code planteur": "ECA3", "Plantations OCEAN": 0, "Unités référentiel": 1, "Écart": -1}])


class TestReperage(unittest.TestCase):
    def test_onglet_et_colonne(self):
        self.assertEqual(trouver_onglet(["Per farm", "Per farmer "], "per farmer"), "Per farmer ")
        cols = ["1. Identifiant interne", "2. Identifiant d’unité agricole*\nAucun doublon"]
        self.assertEqual(trouver_colonne(cols, "2. Identifiant d'unite agricole"), cols[1])
        with self.assertRaises(ValueError):
            trouver_colonne(cols, "CODE PLANTATION")


if __name__ == "__main__":
    unittest.main()
