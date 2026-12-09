"""Registre des membres du groupe RA (GMR) : règles du domaine et lecture d'un vrai fichier."""

import unittest

import pandas as pd

from traca.domaine import gmr as dg
from traca.infrastructure.fichiers import RACINE


def exploitations(*lignes):
    """lignes : (id, superficie totale, nb unités, genre, année de naissance)."""
    df = pd.DataFrame(lignes, columns=["id", "superficie_totale", "nb_unites", "genre", "annee_naissance"])
    df = df.assign(village=" Keibly ", district="MONTAGNE", type_exploitation="Petite plantation", prenom="A",
                   nom="B", telephone="Non disponible", travailleurs_permanents=0, travailleurs_temporaires=0,
                   inspecteur="X", inspection_annee=2025, inspection_mois=5, inspection_jour=29)
    return dg.preparer_exploitations(df)


def produits(*lignes):
    """lignes : (id, superficie certifiée, estimation, récolte an passé, vendu)."""
    df = pd.DataFrame(lignes, columns=["id", "superficie_certifiee", "estimation_recolte", "recolte_precedente",
                                       "vendu_precedent"]).assign(produit="Cacao")
    return dg.preparer_produits(df)


def unites(*lignes):
    """lignes : (id, id unité, superficie, latitude, longitude)."""
    return dg.preparer_unites(pd.DataFrame(lignes, columns=["id", "id_unite", "superficie", "latitude", "longitude"]))


class Gmr(unittest.TestCase):
    def setUp(self):
        self.e = exploitations(("A1", 5, "2", "Homme", "1980"), ("A2", 2, 1, "Femme", 2015), ("A3", 4, 1, "H", 1970))
        self.p = produits(("A1", 3, 1800, 1700, 1900), ("A2", 2.5, 1500, 1400, 1000), ("A3", 1, 600, 0, 0))
        self.u = unites(("A1", "A1 P1", 2, "6.05", "-7.45"), ("A1", "A1 P2", 1, 6.06, 7.46),
                        ("A2", "A2 P1", 2.5, 6.07, -7.47))

    def test_preparation(self):
        self.assertEqual(self.e.loc[0, "village"], "Keibly")
        self.assertTrue(pd.isna(self.e.loc[0, "telephone"]))  # « Non disponible » -> manquant
        self.assertEqual(self.e.loc[0, "date_inspection"], pd.Timestamp("2025-05-29"))
        self.assertEqual(self.u["plus_grande_unite"].tolist(), [True, False, True])

    def test_consolide(self):
        c = dg.consolider(self.e, self.p, self.u).set_index("id")
        self.assertEqual(c.loc["A1", "nb_unites_reel"], 2)
        self.assertEqual(c.loc["A1", "superficie_unites"], 3)
        self.assertEqual(c.loc["A1", "latitude"], 6.05)  # plus grande unité
        self.assertEqual(c.loc["A1", "rendement_estime"], 600)
        self.assertEqual(c.loc["A3", "nb_unites_reel"], 0)

    def test_controles(self):
        an = dg.controler(self.e, self.p, self.u)
        par = {(r["Contrôle"].split(" (")[0], r["Identifiant"]) for _, r in an.iterrows()}
        self.assertIn(("Volume vendu supérieur à la récolte de l'année précédente", "A1"), par)
        self.assertIn(("Superficie certifiée supérieure à la superficie totale", "A2"), par)
        self.assertIn(("Âge improbable", "A2"), par)
        self.assertIn(("Genre non reconnu", "A3"), par)
        self.assertIn(("Exploitation sans unité agricole", "A3"), par)
        self.assertIn(("Coordonnées hors de la zone attendue", "A1 P2"), par)
        self.assertNotIn(("Nombre d'unités déclaré ≠ unités de l'onglet 3", "A1"), par)  # 2 = 2

    def test_completude(self):
        comp = dg.completude(self.e).set_index("Colonne")
        self.assertEqual(comp.loc["Téléphone", "Remplies"], 0)
        self.assertEqual(comp.loc["Village", "Taux de remplissage"], 1)


FICHIERS = sorted(RACINE.glob("GMR*.xlsx"))


@unittest.skipUnless(FICHIERS, "aucun fichier GMR dans le dossier du projet")
class LectureGmr(unittest.TestCase):
    def test_lecture(self):
        from traca.application.gmr import charger_gmr, exporter
        r = charger_gmr(FICHIERS[0].read_bytes())
        self.assertGreater(r.indicateurs.membres, 0)
        self.assertEqual(r.consolide["id"].nunique(), len(r.consolide))
        self.assertTrue(r.consolide["ligne_excel"].notna().all())
        self.assertEqual(exporter(r)[:2], b"PK")


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(FICHIERS, "aucun fichier GMR dans le dossier du projet")
class FeuillesOrigine(unittest.TestCase):
    """Les onglets 1, 2 et 3 sont restitués sans aucune modification."""

    def test_valeurs_identiques(self):
        import io

        import openpyxl

        from traca.infrastructure.excel.gmr import lire_feuilles_origine
        data = FICHIERS[0].read_bytes()
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        for f in lire_feuilles_origine(data).values():
            ws, t = wb[f.titre], f.tableau
            for r in range(f.ligne_entete + 1, ws.max_row + 1):
                for c in range(1, ws.max_column + 1):
                    v = ws.cell(r, c).value
                    if v is not None:
                        lu = t.loc[r].iloc[c - 1]
                        self.assertEqual((lu, type(lu)), (v, type(v)), f"{f.titre} {ws.cell(r, c).coordinate}")

    def test_export_identique(self):
        import io

        import openpyxl

        from traca.infrastructure.excel.gmr import extraire_feuilles
        data = FICHIERS[0].read_bytes()
        a = openpyxl.load_workbook(io.BytesIO(data))
        b = openpyxl.load_workbook(io.BytesIO(extraire_feuilles(data)))
        self.assertEqual(len(b.sheetnames), 3)
        for titre in b.sheetnames:
            for ra, rb in zip(a[titre].iter_rows(values_only=True), b[titre].iter_rows(values_only=True)):
                self.assertEqual(ra, rb)
