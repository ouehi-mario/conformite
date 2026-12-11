"""Registres OCEAN aux en-têtes français ou anglais (« Code Plantation » / « Farm Code »…)."""

import io
import unittest

import openpyxl
import pandas as pd

from tests.test_completion import _xlsx
from traca.application.completion import (AJOUTEE, RECALCULEE, REMPLACEMENTS, REMPLIE, au_format_reference,
                                          completer)

from traca.domaine.completion import Referentiels, colonnes_manquantes, completer_plantations, completer_planteurs
from traca.domaine.entetes import canon, synonymes
from traca.infrastructure.excel.conformite import trouver_colonne

# Per farm / Per farmer d'un registre en anglais (en-têtes du registre Soleil, « Section » avec espace finale)
PER_FARM_EN = pd.DataFrame({"Farmer Code": ["SOL-1", "SOL-1", "SOL-2"], "Farm Code": ["SOL-1-P1", "SOL-1-P2", "SOL-2-P1"],
                            "Area (Ha)": [1.0, 3.0, 2.0], "Gender": ["M", "M", "F"], "Section ": ["A", "B", "C"],
                            "Average Yield (kg/ha)": [500, 600, 700], "Average Estimation (kg)": [500, 1800, 1400],
                            "Certification": ["RA", "RA", "RA"], "Warehouse Name": ["W1", "W2", "W3"],
                            "Country": ["CI", "CI", "CI"]},
                           index=pd.RangeIndex(2, 5, name="Ligne"))
PER_FARMER_EN = pd.DataFrame({"Farmer Code": ["SOL-1", "SOL-2"]}, index=pd.RangeIndex(2, 4, name="Ligne"))


class TestEquivalences(unittest.TestCase):
    def test_canon_et_synonymes(self):
        self.assertEqual(canon("Farm Code"), canon("Code Plantation"))
        self.assertEqual(canon("Section "), canon("Section"))
        self.assertEqual(canon("#farms"), canon("#plantations"))
        self.assertEqual(canon("Estimation (kg)"), canon("Estimation moyenne (kg)"))
        self.assertNotEqual(canon("Farmer Code"), canon("Farm Code"))
        self.assertEqual(synonymes("Code Plantation"), ("Code Plantation", "Farm Code"))
        self.assertEqual(synonymes("wkt_geom"), ("wkt_geom",))

    def test_colonnes_anglaises_comptent_comme_presentes(self):
        ref = ["wkt_geom", "Code Producteur", "Code Plantation", "Aire (Ha)", "Genre", "Section",
               "Rendement moyen (kg/ha)", "Estimation moyenne (kg)", "Nom entrepôt", "Pays", "Longitude"]
        self.assertEqual(colonnes_manquantes(ref, ["wkt_geom"] + list(PER_FARM_EN.columns)), ["Longitude"])

    def test_trouver_colonne_avec_equivalents(self):
        cols = list(PER_FARM_EN.columns)
        self.assertEqual(trouver_colonne(cols, *synonymes("Code Plantation")), "Farm Code")
        self.assertEqual(trouver_colonne(cols, *synonymes("Code Producteur")), "Farmer Code")
        self.assertEqual(trouver_colonne(["4. Superficie des produits (ha)"], "4, Superficie", "4. Superficie"),
                         "4. Superficie des produits (ha)")
        with self.assertRaisesRegex(ValueError, "« Code Plantation » ou « Farm Code »"):
            trouver_colonne(["X"], *synonymes("Code Plantation"))


class TestCompletionAnglais(unittest.TestCase):
    def _planteurs(self, colonne, refs=None):
        return completer_planteurs(colonne, PER_FARMER_EN, "Farmer Code", PER_FARM_EN, "Farmer Code", "Farm Code",
                                   refs or Referentiels())

    def test_per_farmer_depuis_per_farm_anglais(self):
        self.assertEqual(self._planteurs("Total area (ha)").valeurs, {2: 4.0, 3: 2.0})
        self.assertEqual(self._planteurs("#plantations").valeurs, {2: 2, 3: 1})
        self.assertEqual(self._planteurs("Rendement moyen (kg/ha)").valeurs, {2: 575.0, 3: 700.0})  # (500+1800)/4
        self.assertEqual(self._planteurs("Estimation moyenne (kg)").valeurs, {2: 2300, 3: 1400})
        self.assertEqual(self._planteurs("Section").valeurs, {2: "B", 3: "C"})       # plus grande surface
        self.assertEqual(self._planteurs("Nom entrepôt").valeurs, {2: "W2", 3: "W3"})
        self.assertEqual(self._planteurs("Pays").valeurs, {2: "CI", 3: "CI"})
        self.assertEqual(self._planteurs("Certification").valeurs, {2: "RA", 3: "RA"})

    def test_code_ra_a_un_format_pres(self):
        # RA écrit « SOL-1 P1 » (espace) ce qu'OCEAN écrit « SOL-1-P1 »
        refs = Referentiels(ra_planteurs={"SOL-1"}, ra_unites={"SOL-1 P1": {"latitude": 6.1, "longitude": -7.4}})
        lat = completer_plantations("Latitude", PER_FARM_EN, "Farm Code", "Farmer Code", refs)
        self.assertEqual(lat.valeurs, {2: 6.1})
        cert = completer_plantations("Certification", PER_FARM_EN, "Farm Code", "Farmer Code", refs)
        self.assertEqual(cert.valeurs, {2: "RA"})

    def test_format_ambigu_pas_de_secours(self):
        refs = Referentiels(ra_unites={"SOL-1 P1": {"latitude": 1, "longitude": 1},
                                       "SOL 1-P1": {"latitude": 2, "longitude": 2}})
        self.assertEqual(refs.cle("ra_unites", "SOL-1-P1"), "SOL-1-P1")  # deux candidats : pas de rapprochement
        self.assertEqual(refs.cle("ra_unites", "SOL-1 P1"), "SOL-1 P1")  # la clé exacte reste prioritaire



class TestSecoursRaParPlantation(unittest.TestCase):
    """Le RA ne donne superficie et estimation que par planteur : pour un planteur à plusieurs plantations,
    unité RA (onglet 3) et estimation répartie au prorata des superficies des unités."""
    REFS = Referentiels(ra_produits={"SOL-1": {"superficie": 4.0, "estimation": 2000.0},
                                     "SOL-2": {"superficie": 2.5, "estimation": 1000.0}},
                        ra_unites={"SOL-1 P1": {"superficie": 1.0, "planteur": "SOL-1"},
                                   "SOL-1 P2": {"superficie": 3.0, "planteur": "SOL-1"}})

    def _col(self, colonne):
        return completer_plantations(colonne, PER_FARM_EN, "Farm Code", "Farmer Code", self.REFS).valeurs

    def test_aire_estimation_rendement(self):
        self.assertEqual(self._col("Aire (Ha)"), {2: 1.0, 3: 3.0, 4: 2.5})            # SOL-2 : une plantation
        self.assertEqual(self._col("Estimation moyenne (kg)"), {2: 500.0, 3: 1500.0, 4: 1000.0})
        self.assertEqual(self._col("Rendement moyen (kg/ha)"), {2: 500.0, 3: 500.0, 4: 400.0})

    def test_unite_absente_pas_de_total_copie(self):
        refs = Referentiels(ra_produits={"SOL-1": {"superficie": 4.0, "estimation": 2000.0}})
        aire = completer_plantations("Aire (Ha)", PER_FARM_EN, "Farm Code", "Farmer Code", refs).valeurs
        self.assertEqual(aire, {})  # jamais le total du planteur sur chaque plantation


class TestCompleterRegistreAnglais(unittest.TestCase):
    REFERENCE = _xlsx({"Per farm": [["Code Producteur", "Code Plantation", "Aire (Ha)", "Estimation moyenne (kg)",
                                     "Pays"]],
                       "Per farmer": [["Farmer Code", "Nom Producteur", "Total area (ha)", "#plantations",
                                       "Estimation moyenne (kg)"]]})
    REGISTRE = _xlsx({"Per farm": [["Farmer Code", "Farm Code", "Area (Ha)", "Average Estimation (kg)"],
                                   ["SOL-1", "SOL-1-P1", 1.0, 500], ["SOL-1", "SOL-1-P2", 3.0, 1800],
                                   ["SOL-2", "SOL-2-P1", 2.0, 1400]],
                      "Per farmer": [["Farmer Code", "Farmer Name", "Total Area (Ha)", "#farms", "Estimation (kg)"],
                                     ["SOL-1", "A", 4.0, 2, None], ["SOL-2", "B", 2.0, 1, None]]})

    def test_colonnes_anglaises_et_colonne_vide_remplie(self):
        res = completer(self.REGISTRE, self.REFERENCE)
        statuts = dict(zip(res.rapport["Onglet"] + "|" + res.rapport["Colonne de la référence"], res.rapport["Statut"]))
        self.assertEqual(statuts["Per farm|Pays"], AJOUTEE)
        self.assertEqual(statuts["Per farmer|Estimation moyenne (kg)"], REMPLIE)
        self.assertEqual(sum(s == AJOUTEE for s in statuts.values()), 1)   # rien d'autre n'est ajouté
        wb = openpyxl.load_workbook(io.BytesIO(res.fichier))
        pf = [[c.value for c in r] for r in wb["Per farmer"].iter_rows()]
        self.assertEqual(pf[0], ["Farmer Code", "Farmer Name", "Total Area (Ha)", "#farms", "Estimation (kg)"])
        self.assertEqual([r[4] for r in pf[1:]], [2300, 1400])           # somme des estimations Per farm

    def test_total_area_recalcule_apres_remplacement(self):
        ra = _xlsx({"1. l'exploitation agricole": [[], ["1. Identifiant interne unique"], ["SOL-1"], ["SOL-2"]],
                    "2. Produit agricole certifié": [[], ["1. Identifiant interne unique", "4. Superficie (ha)",
                                                          "5. Estimation totale"], ["SOL-1", 5.0, 2500], ["SOL-2", 2.2, 900]],
                    "3. Unité agricole": [[], ["1. Identifiant interne unique", "2. Identifiant d'unité agricole",
                                               "3. Superficie de l'unité agricole (ha)", "4. Latitude", "5. Longitude"],
                                          ["SOL-1", "SOL-1 P1", 1.5, 6.1, -7.4], ["SOL-1", "SOL-1 P2", 3.5, 6.2, -7.5],
                                          ["SOL-2", "SOL-2 P1", 2.2, 6.3, -7.6]]})
        res = completer(self.REGISTRE, self.REFERENCE, ra=ra, remplacements=REMPLACEMENTS)
        ligne = res.rapport[res.rapport["Colonne de la référence"] == "Total area (ha)"].iloc[0]
        self.assertEqual(ligne["Statut"], RECALCULEE)
        wb = openpyxl.load_workbook(io.BytesIO(res.fichier))
        self.assertEqual([r[2].value for r in wb["Per farm"].iter_rows(min_row=2)], [1.5, 3.5, 2.2])
        self.assertEqual([r[2].value for r in wb["Per farmer"].iter_rows(min_row=2)], [5.0, 2.2])  # 1.5 + 3.5 ; 2.2
        self.assertEqual([r[4].value for r in wb["Per farmer"].iter_rows(min_row=2)], [2500, 900])

    def test_sans_remplacement_total_area_inchange(self):
        res = completer(self.REGISTRE, self.REFERENCE)
        ligne = res.rapport[res.rapport["Colonne de la référence"] == "Total area (ha)"].iloc[0]
        self.assertEqual(ligne["Statut"], "Déjà présente : inchangée")

    def test_format_reference_depuis_registre_anglais(self):
        data, bilan = au_format_reference(self.REGISTRE, self.REFERENCE)
        ws = openpyxl.load_workbook(io.BytesIO(data))["Per farm"]
        self.assertEqual([c.value for c in next(ws.iter_rows(min_row=2, max_row=2))], ["SOL-1", "SOL-1-P1", 1, 500, None])


if __name__ == "__main__":
    unittest.main()
