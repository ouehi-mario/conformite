import io
import unittest
import zipfile

import openpyxl
import pandas as pd

from traca.domaine.completion import (SRC_CALCUL, SRC_FT, SRC_OCEAN, SRC_RA, Colonne, Referentiels,
                                      colonnes_manquantes, completer_plantations, completer_planteurs,
                                      estimation_aire_rendement)
from traca.infrastructure.excel.ajout_colonnes import NouvelleColonne, ajouter_colonnes
from traca.infrastructure.excel.remplacement_cellules import remplacer_cellules
from traca.application.completion import au_format_reference


def _refs() -> Referentiels:
    return Referentiels(
        ft_planteurs={"ECA1", "ECA2"}, ra_planteurs={"ECA1", "ECA3"},
        ft_plantations={"ECA1-1": {"superficie": 1.0, "rendement": 500, "estimation": 500, "latitude": 5.1,
                                   "longitude": -6.1},
                        "ECA1-2": {"superficie": 3.0, "rendement": 700, "estimation": 2100, "latitude": None,
                                   "longitude": -6.2}},
        ra_unites={"ECA1-2": {"latitude": 5.3, "longitude": -6.3}, "ECA3-1": {"latitude": 5.4, "longitude": -6.4}},
        ra_produits={"ECA3": {"superficie": 2.0, "estimation": 1300.0}})


PER_FARM = pd.DataFrame({"Code Producteur": ["ECA1", "ECA1", "ECA3"], "Code Plantation": ["ECA1-1", "ECA1-2", "ECA3-1"],
                         "Aire (Ha)": [1.5, 2.5, 2.0], "Genre": ["M", "F", "F"], "Section": ["A", "B", "C"]},
                        index=pd.RangeIndex(2, 5, name="Ligne"))
PER_FARMER = pd.DataFrame({"Farmer Code": ["ECA1", "ECA3", "ECA9"]}, index=pd.RangeIndex(2, 5, name="Ligne"))


class TestDomaine(unittest.TestCase):
    def test_colonnes_manquantes(self):
        self.assertEqual(colonnes_manquantes(["Farmer Code", "Nom entrepôt", "Genre"], ["farmer code ", "Nom entrepot"]),
                         ["Genre"])

    def _planteurs(self, colonne):
        return completer_planteurs(colonne, PER_FARMER, "Farmer Code", PER_FARM, "Code Producteur",
                                   "Code Plantation", _refs())

    def test_planteurs(self):
        self.assertEqual(self._planteurs("Total area (ha)").valeurs, {2: 4.0, 3: 2.0})
        self.assertEqual(self._planteurs("#plantations").valeurs, {2: 2, 3: 1})
        g = self._planteurs("Genre")
        self.assertEqual(g.valeurs, {2: "F", 3: "F"})  # dominante par surface (2,5 ha F > 1,5 ha M)
        self.assertEqual(set(g.sources.values()), {SRC_OCEAN})
        r = self._planteurs("Rendement moyen (kg/ha)")
        self.assertEqual(r.valeurs, {2: 650.0, 3: 650.0})  # FT : (500 + 2100) / (1 + 3) ; RA 1300/2
        self.assertEqual(r.sources, {2: SRC_FT, 3: SRC_RA})
        e = self._planteurs("Estimation moyenne (kg)")
        self.assertEqual(e.valeurs, {2: 2600, 3: 1300.0})
        c = self._planteurs("Certification")
        self.assertEqual(c.valeurs, {2: "FT/RA", 3: "RA"})
        self.assertEqual(self._planteurs("Colonne inconnue").valeurs, {})

    def test_rendement_estimation_depuis_per_farm(self):
        pf = PER_FARM.assign(**{"Rendement moyen (kg/ha)": [600, 400, None],
                                "Estimation moyenne (kg)": [900, 1000, None]})
        r = completer_planteurs("Rendement moyen (kg/ha)", PER_FARMER, "Farmer Code", pf, "Code Producteur",
                                "Code Plantation", _refs())
        e = completer_planteurs("Estimation moyenne (kg)", PER_FARMER, "Farmer Code", pf, "Code Producteur",
                                "Code Plantation", _refs())
        # pondéré : (900 + 1000) / (1,5 + 2,5) ; ECA3 vide → RA 1300/2
        self.assertEqual(r.valeurs, {2: 475.0, 3: 650.0})
        self.assertEqual(r.sources, {2: SRC_OCEAN, 3: SRC_RA})
        # sans colonne Estimation : rendement × aire de chaque plantation, (600×1,5 + 400×2,5) / 4
        r2 = completer_planteurs("Rendement moyen (kg/ha)", PER_FARMER, "Farmer Code",
                                 pf.drop(columns="Estimation moyenne (kg)"), "Code Producteur", "Code Plantation",
                                 _refs())
        self.assertEqual(r2.valeurs, {2: 475.0, 3: 650.0})
        self.assertEqual(e.valeurs, {2: 1900, 3: 1300.0})
        self.assertEqual(e.sources, {2: SRC_OCEAN, 3: SRC_RA})

    def test_certification_ra_seulement(self):
        pf = PER_FARM.assign(Certification=["FT/RA", "RA ", "RA"])
        c = completer_planteurs("Certification", PER_FARMER, "Farmer Code", pf, "Code Producteur",
                                "Code Plantation", _refs())
        # ECA1 : une plantation FT/RA → référentiels (FT/RA) ; ECA3 : tout « RA » dans Per farm → « RA »
        self.assertEqual(c.valeurs, {2: "FT/RA", 3: "RA"})
        self.assertEqual(c.sources[3], SRC_OCEAN)

    def test_plantations(self):
        refs = _refs()
        lon = completer_plantations("Longitude", PER_FARM, "Code Plantation", "Code Producteur", refs)
        lat = completer_plantations("Latitude", PER_FARM, "Code Plantation", "Code Producteur", refs)
        # ECA1-2 : latitude FT vide → les deux coordonnées viennent du RA (même source)
        self.assertEqual(lon.valeurs, {2: -6.1, 3: -6.3, 4: -6.4})
        self.assertEqual(lat.valeurs, {2: 5.1, 3: 5.3, 4: 5.4})
        self.assertEqual(lat.sources, {2: SRC_FT, 3: SRC_RA, 4: SRC_RA})
        cert = completer_plantations("Certification", PER_FARM, "Code Plantation", "Code Producteur", refs)
        self.assertEqual(cert.valeurs, {2: "FT", 3: "FT/RA", 4: "RA"})
        aire = completer_plantations("Aire (Ha)", PER_FARM, "Code Plantation", "Code Producteur", refs)
        self.assertEqual(aire.valeurs, {2: 1.0, 3: 3.0, 4: 2.0})  # FT, sinon RA (ECA3)
        self.assertEqual(aire.sources, {2: SRC_FT, 3: SRC_FT, 4: SRC_RA})
        est = completer_plantations("Estimation moyenne (kg)", PER_FARM, "Code Plantation", "Code Producteur", refs)
        self.assertEqual(est.valeurs, {2: 500, 3: 2100, 4: 1300.0})


class TestAjoutColonnes(unittest.TestCase):
    def test_ajout(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Per farmer "
        ws.append(["Farmer Code", None, "Nom"])
        ws.append(["ECA1", "=TRIM(A2)", "Awa & Co"])
        ws.append(["ECA2", "=TRIM(A3)", "Koffi"])
        ws.auto_filter.ref = "A1:C3"
        wb.create_sheet("Per farm").append(["x", 1.5])
        src = io.BytesIO()
        wb.save(src)
        out = ajouter_colonnes(src.getvalue(), {"Per farmer ": [
            NouvelleColonne("Total area (ha)", {2: 1.5, 3: 2}), NouvelleColonne("Genre <M/F>", {3: "F & M"})]})
        w = openpyxl.load_workbook(io.BytesIO(out))["Per farmer "]
        self.assertEqual([c.value for c in w[1]], ["Farmer Code", None, "Nom", "Total area (ha)", "Genre <M/F>"])
        self.assertEqual([c.value for c in w[2]], ["ECA1", "=TRIM(A2)", "Awa & Co", 1.5, None])
        self.assertEqual([c.value for c in w[3]], ["ECA2", "=TRIM(A3)", "Koffi", 2, "F & M"])
        self.assertEqual(w.auto_filter.ref, "A1:E3")
        zi, zo = zipfile.ZipFile(src), zipfile.ZipFile(io.BytesIO(out))
        self.assertEqual(zi.read("xl/worksheets/sheet2.xml"), zo.read("xl/worksheets/sheet2.xml"))

    def test_rien(self):
        self.assertEqual(ajouter_colonnes(b"x", {"A": []}), b"x")


class TestRemplacerCellules(unittest.TestCase):
    def test_remplacement(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Per farm"
        ws.append(["Code", "Rendement", "Estimation", "Note"])
        ws.append(["ECA1-1", 600, 949.2, "x"])
        ws.append(["ECA1-2", 500, None, "y"])
        ws["B2"].number_format = "0.00"
        wb.create_sheet("Autre").append([1])
        src = io.BytesIO()
        wb.save(src)
        out = remplacer_cellules(src.getvalue(), {"Per farm": {"B2": 587, "C2": 927.0, "C3": 1200}})
        w = openpyxl.load_workbook(io.BytesIO(out))["Per farm"]
        self.assertEqual([c.value for c in w[2]], ["ECA1-1", 587, 927, "x"])
        self.assertEqual([c.value for c in w[3]], ["ECA1-2", 500, 1200, "y"])  # cellule vide créée à sa place
        self.assertEqual(w["B2"].number_format, "0.00")  # style gardé
        zi, zo = zipfile.ZipFile(src), zipfile.ZipFile(io.BytesIO(out))
        self.assertEqual(zi.read("xl/worksheets/sheet2.xml"), zo.read("xl/worksheets/sheet2.xml"))


def _xlsx(onglets: dict) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for titre, lignes in onglets.items():
        ws = wb.create_sheet(titre)
        for r in lignes:
            ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


class TestFormatReference(unittest.TestCase):
    def test_colonnes_et_ordre_de_la_reference(self):
        reference = _xlsx({"Per farmer": [["Farmer Code", "Nom Producteur", "Genre", "Pays"]]})
        registre = _xlsx({"Per farmer ": [["Genre", "Farmer Code", "IN RA", "nom producteur"],
                                          ["M", "ECA1", "OUI", "Awa"], ["F", "ECA2", "OUI", "Koffi"]]})
        data, bilan = au_format_reference(registre, reference)
        ws = openpyxl.load_workbook(io.BytesIO(data))["Per farmer"]
        self.assertEqual([[c.value for c in r] for r in ws.iter_rows()],
                         [["Farmer Code", "Nom Producteur", "Genre", "Pays"], ["ECA1", "Awa", "M", None],
                          ["ECA2", "Koffi", "F", None]])
        self.assertEqual(bilan.iloc[0]["Colonnes vides (absentes du registre)"], "Pays")
        self.assertEqual(bilan.iloc[0]["Colonnes du registre non reprises"], "IN RA")


class TestEstimationSuperficieRendement(unittest.TestCase):
    """Estimation écrite = superficie × rendement moyen de la ligne (règle validée le 22/12/2026)."""

    REFERENCE = {"Per farm": [["Code Producteur", "Code Plantation", "Aire (Ha)", "Rendement moyen (kg/ha)",
                               "Estimation moyenne (kg)"]],
                 "Per farmer": [["Farmer Code", "Total area (ha)", "Rendement moyen (kg/ha)",
                                 "Estimation moyenne (kg)"]]}

    def test_domaine(self):
        t = pd.DataFrame({"a": [1.5, None, 2.0], "r": [600, 500, None]}, index=[2, 3, 4])
        base = Colonne()
        base.poser(3, 999, SRC_FT)
        base.poser(4, 1300, SRC_RA)
        e = estimation_aire_rendement(t, "a", "r", base)
        self.assertEqual(e.valeurs, {2: 900.0, 3: 999, 4: 1300})  # sans aire ou rendement : valeur FT / RA
        self.assertEqual(e.sources, {2: SRC_CALCUL, 3: SRC_FT, 4: SRC_RA})

    def _lire(self, data):
        wb = openpyxl.load_workbook(io.BytesIO(data))
        return {t: [[c.value for c in r] for r in wb[t].iter_rows(min_row=2)] for t in ("Per farm", "Per farmer")}

    def test_colonne_ajoutee(self):
        from traca.application.completion import completer
        registre = _xlsx({"Per farm": [["Code Producteur", "Code Plantation", "Aire (Ha)", "Rendement moyen (kg/ha)"],
                                       ["ECA1", "ECA1-1", 1.5, 600], ["ECA1", "ECA1-2", 2.5, 400],
                                       ["ECA3", "ECA3-1", 2.0, None]],
                          "Per farmer": [["Farmer Code"], ["ECA1"], ["ECA3"]]})
        r = completer(registre, _xlsx(self.REFERENCE))
        lu = self._lire(r.fichier)
        self.assertEqual([l[4] for l in lu["Per farm"]], [900, 1000, None])
        # Per farmer : 4 ha, (900 + 1000) / 4 = 475 kg/ha, 4 × 475 = 1900 kg
        self.assertEqual(lu["Per farmer"], [["ECA1", 4, 475, 1900], ["ECA3", 2, None, None]])

    def test_remplacement(self):
        from traca.application.completion import REMPLACEMENTS, completer
        ft = _xlsx({"Producteurs": [["Registre"], [None], ["CODE DES MEMBRES"], ["ECA1"]],
                    "Plantations": [["CODE PLANTATION", "SUPERFICIE", "rendement moyen", "Estimaion", "LATITUDE",
                                     "LONDITUDE"], ["ECA1-1", 1.0, 500, 700, 5.1, -6.1]]})
        registre = _xlsx({"Per farm": [["Code Producteur", "Code Plantation", "Aire (Ha)", "Rendement moyen (kg/ha)",
                                        "Estimation moyenne (kg)"],
                                       ["ECA1", "ECA1-1", 1.5, 600, 900], ["ECA1", "ECA1-2", 2.0, 300, 10]],
                          "Per farmer": [["Farmer Code"], ["ECA1"]]})
        r = completer(registre, _xlsx(self.REFERENCE), ft=ft, remplacements=REMPLACEMENTS)
        lu = self._lire(r.fichier)
        # ECA1-1 : aire et rendement du FT → 1 × 500 (et non « Estimaion » 700) ; ECA1-2 absent du FT : 2 × 300
        self.assertEqual([l[2:] for l in lu["Per farm"]], [[1, 500, 500], [2, 300, 600]])
        self.assertEqual(lu["Per farmer"], [["ECA1", 3, 366.67, 1100.01]])
        est = r.rapport.set_index(["Onglet", "Colonne de la référence"]).loc[("Per farm", "Estimation moyenne (kg)")]
        self.assertEqual(est["dont superficie × rendement"], 2)


if __name__ == "__main__":
    unittest.main()
