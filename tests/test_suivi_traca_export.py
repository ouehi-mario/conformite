"""Tests de l'export Excel de la feuille SUIVI TRACA et de sa relecture (ordre des lots, saisies)."""

import datetime as dt
import io
import unittest

import openpyxl
import pandas as pd

from traca.application import suivi_traca as cas
from traca.domaine import suivi_traca as stt
from traca.domaine.livraisons import prepare_livraison
from traca.domaine.registre import prepare_registre
from traca.infrastructure.excel import suivi_traca as excel_traca


def registre(*lignes):
    """lignes : (code, nom, aire, estimation)."""
    return prepare_registre(pd.DataFrame(lignes, columns=["Code planteur", "Producteur", "Aire total (ha)",
                                                          "Estimation (Kg)"]))


def livraisons(*lignes):
    """lignes : (Farmer_ID, Farm_ID, poids, lot, date, sacs)."""
    return prepare_livraison(pd.DataFrame(lignes, columns=[
        "Farmer_ID", "Farm_ID", "Net Weight (KG)", "Export lot N°/Connaissement",
        "Date of purchase from cooperative", "Nb Sacs"]).assign(**{"Source.Name": "fiche.xlsx"}))


REG = registre(("A1", "KONE", 2.0, 1000), ("A2", "TRAORE", 1.0, 500), ("A3", "KOFFI", 1.0, 400))
LIV = livraisons(("A1", "A1-P1", 300, "1001", "2026-01-10", 5),
                 ("A1", "A1-P1", 500, "1002", "2026-02-20", 8),
                 ("A3", "A3-P1", 450, "1002", "2026-02-21", 7),
                 ("B9", "B9-P1", 120, "1001", "2026-01-12", 2))


def exporter(reg=REG, liv=LIV, ajouter=False, titre=stt.TITRE):
    res = stt.build(reg, liv, ajouter_manquants=ajouter)
    data = cas.exporter(res["table"], res["lots"], res["ind"], titre)
    return res, data, openpyxl.load_workbook(io.BytesIO(data))


def lignes(ws):
    """{CODE PLANTEUR (A) ou CODE PLANTEUR LIVRAISON (C) : n° de ligne} des données (à partir de la ligne 8)."""
    return {(ws.cell(r, 1).value if ws.cell(r, 1).value != "-" else ws.cell(r, 3).value): r
            for r in range(8, ws.max_row + 1) if ws.cell(r, 1).value}


class ExportSuiviTraca(unittest.TestCase):
    def test_structure(self):
        res, _, wb = exporter(titre="SUIVI LIVRAISON (RA) SCANCCB 26-27")
        ws = wb[stt.SHEET_NAME]
        self.assertEqual(ws["B1"].value, "SUIVI LIVRAISON (RA) SCANCCB 26-27")
        self.assertEqual(ws["B2"].value, stt.EXPLICATION)
        # en-têtes : ligne 6 (A à Q), lots en ligne 5, sous-colonnes en ligne 7
        self.assertEqual([ws.cell(6, c).value for c in (1, 2, 3, 13, 15, 16, 17)],
                         ["CODE PLANTEUR", "CODE PLANTATION (Livraison)", "CODE PLANTEUR LIVRAISON",
                          "LIV TOTAL 2025-2026 (Kg)", "% LIV", "OBSERVATION", "NBRE SACS TOTAL"])
        self.assertEqual([ws.cell(7, c).value for c in (8, 9)], ["Estimation", "Rendement (Kg/Ha)"])
        self.assertEqual(res["lots"], ["1001", "1002"])                  # ordre des dates
        self.assertEqual([ws.cell(5, c).value for c in (18, 22)], [1001, 1002])
        self.assertEqual([ws.cell(6, c).value for c in (18, 22)], ["Chargement 1", "Chargement 2"])
        self.assertEqual([ws.cell(7, c).value for c in range(18, 22)], stt.SOUS_COLS)
        self.assertEqual(ws.freeze_panes, "E8")
        self.assertEqual(ws.auto_filter.ref, "A7:Y10")

    def test_valeurs_des_planteurs(self):
        _, _, wb = exporter()
        ws = wb[stt.SHEET_NAME]
        r = lignes(ws)
        self.assertEqual(list(r), ["A1", "A2", "A3"])                     # ordre du registre, sans B9
        a1 = r["A1"]
        self.assertEqual([ws.cell(a1, c).value for c in (2, 3, 4, 7, 8, 9)],
                         ["A1-P1", "A1", "KONE", 2.0, 1000, 500])
        self.assertEqual(ws.cell(a1, 11).value, dt.datetime(2026, 2, 20))  # DERNIÈRE LIVRAISON
        self.assertEqual([ws.cell(a1, c).value for c in (12, 13, 14)], [2, 800, 200])
        self.assertAlmostEqual(ws.cell(a1, 15).value, 0.8)
        self.assertEqual(ws.cell(a1, 16).value, stt.OBS_ALERTE)
        self.assertEqual(ws.cell(a1, 17).value, 13)                        # 5 + 8 sacs
        # chargements : DATE, POIDS, NBRE SACS, N° BA
        self.assertEqual([ws.cell(a1, c).value for c in range(18, 22)], [dt.datetime(2026, 1, 10), 300, 5, None])
        self.assertEqual([ws.cell(a1, c).value for c in range(22, 26)], [dt.datetime(2026, 2, 20), 500, 8, None])
        # sans livraison : dates vides, poids 0, « - » pour les codes de livraison
        a2 = r["A2"]
        self.assertEqual([ws.cell(a2, c).value for c in (2, 3, 11, 13, 16)], ["-", "-", None, 0, stt.OBS_AUCUNE])
        self.assertEqual([ws.cell(a2, c).value for c in (18, 19, 20)], [None, 0, None])
        a3 = r["A3"]
        self.assertEqual(ws.cell(a3, 16).value, stt.OBS_DEP)               # 450 / 400 > 100 %
        self.assertEqual(ws.cell(a3, 14).value, -50)

    def test_totaux_et_indicateurs(self):
        _, _, wb = exporter()
        ws = wb[stt.SHEET_NAME]
        self.assertEqual(ws.cell(4, 6).value, "TOTAL")
        self.assertEqual([ws.cell(4, c).value for c in (7, 8, 12, 13, 14, 17)], [4, 1900, 3, 1250, 650, 20])
        self.assertAlmostEqual(ws.cell(4, 15).value, 1250 / 1900)
        self.assertEqual([ws.cell(4, c).value for c in (19, 20, 23, 24)], [300, 5, 950, 15])
        # B9 a livré mais n'est pas au registre
        self.assertEqual(ws["M2"].value, 1)       # producteurs hors registre
        self.assertEqual(ws["P2"].value, 120)     # poids hors registre
        self.assertEqual(ws["U2"].value, 120)     # écart livraisons − suivi
        self.assertEqual(ws["M3"].value, 1)       # lignes hors registre
        self.assertEqual(ws["P3"].value, 0)       # codes en double
        self.assertTrue(ws["R3"].value.startswith("À VÉRIFIER"))

    def test_formats(self):
        _, _, wb = exporter()
        ws = wb[stt.SHEET_NAME]
        a1 = lignes(ws)["A1"]
        self.assertEqual(ws.cell(a1, 7).number_format, "0.0000")
        self.assertEqual(ws.cell(a1, 11).number_format, "dd/mm/yyyy")
        self.assertEqual(ws.cell(a1, 15).number_format, "0%")
        self.assertEqual(ws.cell(a1, 18).number_format, "dd/mm/yyyy")
        self.assertEqual(ws.cell(4, 15).number_format, "0%")
        plages = {str(p.sqref) for p in ws.conditional_formatting}
        self.assertEqual(plages, {"O8:O10", "P8:P10"})

    def test_producteur_ajoute_et_controle_code(self):
        res, _, wb = exporter(ajouter=True)
        ws = wb[stt.SHEET_NAME]
        r = lignes(ws)
        self.assertIn("B9", r)
        self.assertEqual([ws.cell(r["B9"], c).value for c in (1, 3, 4, 13, 16)],
                         ["-", "B9", "-", 120, stt.OBS_HORS])
        self.assertEqual(ws["U2"].value, 0)                                # plus d'écart
        # le CODE PLANTEUR LIVRAISON absent du registre est signalé (C en rouge + onglet de détail)
        self.assertEqual(ws.cell(r["B9"], 3).fill.fgColor.rgb, "FFFFC7CE")
        detail = wb["Contrôle code livraison"]
        self.assertEqual([c.value for c in detail[2]][:3], ["B9", stt.CTRL_ABSENT, "-"])
        self.assertEqual(detail.max_row, 2)

    def test_sans_planteur(self):
        res, _, wb = exporter(reg=registre(), liv=livraisons())
        self.assertTrue(res["table"].empty)
        ws = wb[stt.SHEET_NAME]
        self.assertIsNone(ws.cell(8, 1).value)
        self.assertNotIn("Contrôle code livraison", wb.sheetnames)
        self.assertEqual(ws.auto_filter.ref, "A7:Q8")

    def test_relecture_des_saisies(self):
        res, data, wb = exporter()
        ws = wb[stt.SHEET_NAME]
        r = lignes(ws)
        ws.cell(r["A1"], 24, 9)          # NBRE SACS chargement 2 corrigé à la main
        ws.cell(r["A1"], 25, "BA-77")    # N° BA chargement 2
        ws.cell(r["A2"], 21, "BA-12")    # N° BA seul, chargement 1
        tampon = io.BytesIO()
        wb.save(tampon)
        lots, notes, saisies, titre = cas.lire_mise_en_page(tampon.getvalue())
        self.assertEqual(lots, ("1001", "1002"))
        self.assertEqual(titre, stt.TITRE)
        self.assertEqual(saisies[("A1", "1002")], {"sacs": 9, "ba": "BA-77"})
        self.assertEqual(saisies[("A2", "1001")], {"sacs": None, "ba": "BA-12"})
        self.assertEqual(saisies[("A1", "1001")], {"sacs": 5, "ba": None})  # sacs des livraisons
        # les saisies relues remplacent les valeurs des livraisons, le total suit
        t = stt.apply_saisies(res["table"], res["lots"], saisies).set_index("_cle")
        self.assertEqual(t.at["A1", "NBRE SACS TOTAL"], 14)
        self.assertEqual(t.at["A1", stt.lot_col(2, "1002", "N° BA")], "BA-77")

    def test_ordre_des_lots_conserve(self):
        # une feuille existante impose l'ordre de ses chargements ; un nouveau lot vient après
        _, data, _ = exporter(liv=LIV[LIV["lot"] == "1002"])
        lots, *_ = cas.lire_mise_en_page(data)
        res = cas.construire(REG, LIV, lots, (), False)
        self.assertEqual(res["lots"], ["1002", "1001"])

    def test_classeur_sans_feuille_suivi(self):
        wb = openpyxl.Workbook()
        wb.active.title = "Registre"
        tampon = io.BytesIO()
        wb.save(tampon)
        self.assertIsNone(excel_traca.read_layout(tampon.getvalue()))
        self.assertEqual(cas.lire_mise_en_page(tampon.getvalue()), ((), (), {}, stt.TITRE))
        self.assertEqual(cas.lire_mise_en_page(None), ((), (), {}, stt.TITRE))



class SaisiesSurLeServeur(unittest.TestCase):
    """Sur Streamlit Cloud, aucune saisie n'est lue ni écrite dans un fichier commun à tous les utilisateurs."""

    def setUp(self):
        import os
        import tempfile
        from pathlib import Path
        self._env = os.environ.get("TRACA_FICHIERS_POSTE")
        self._fichier = cas.FICHIER_SAISIES
        self._dossier = tempfile.TemporaryDirectory()
        cas.FICHIER_SAISIES = Path(self._dossier.name) / "saisies.json"

    def tearDown(self):
        import os
        cas.FICHIER_SAISIES = self._fichier
        if self._env is None:
            os.environ.pop("TRACA_FICHIERS_POSTE", None)
        else:
            os.environ["TRACA_FICHIERS_POSTE"] = self._env
        self._dossier.cleanup()

    def test_cloud_sans_fichier(self):
        import os
        os.environ["TRACA_FICHIERS_POSTE"] = "0"
        self.assertFalse(cas.saisies_sur_disque())
        cas.enregistrer_saisies({("A1", "1001"): {"sacs": 3, "ba": "BA-1"}})
        self.assertFalse(cas.FICHIER_SAISIES.exists())
        self.assertEqual(cas.charger_saisies(), {})

    def test_poste_avec_fichier(self):
        import os
        os.environ["TRACA_FICHIERS_POSTE"] = "1"
        self.assertTrue(cas.saisies_sur_disque())
        cas.enregistrer_saisies({("A1", "1001"): {"sacs": 3, "ba": "BA-1"}})
        self.assertTrue(cas.FICHIER_SAISIES.exists())
        self.assertEqual(cas.charger_saisies()[("A1", "1001")]["ba"], "BA-1")

    def test_reprise_d_une_feuille_exportee(self):
        res = stt.build(REG, LIV)
        table = stt.apply_saisies(res["table"], res["lots"], {("A2", "1001"): {"sacs": 4, "ba": "BA-9"}})
        data = cas.exporter(table, res["lots"], res["ind"])
        reprises = cas.saisies_de_feuille(data)
        self.assertEqual(reprises[("A2", "1001")], {"sacs": 4, "ba": "BA-9"})
        self.assertEqual(reprises[("A1", "1002")], {"sacs": 8, "ba": None})   # sacs repris des livraisons
        wb = openpyxl.Workbook()
        tampon = io.BytesIO()
        wb.save(tampon)
        self.assertIsNone(cas.saisies_de_feuille(tampon.getvalue()))         # pas de feuille SUIVI TRACA


if __name__ == "__main__":
    unittest.main()
