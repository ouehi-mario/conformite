"""Couleurs de l'application : un seul endroit (habillage.py), repris à l'identique par .streamlit/config.toml,
seuils du taux de conformité, icône à côté de chaque statut et contraste WCAG AA des textes."""

import tomllib
import unittest
from pathlib import Path

from traca.presentation.streamlit import habillage as hb
from traca.presentation.streamlit import ui

CONFIG = Path(__file__).resolve().parents[1] / ".streamlit" / "config.toml"


def _luminance(couleur: str) -> float:
    rvb = [int(couleur.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    rvb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rvb]
    return 0.2126 * rvb[0] + 0.7152 * rvb[1] + 0.0722 * rvb[2]


def contraste(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class ConfigIdentique(unittest.TestCase):
    def setUp(self):
        self.theme = tomllib.loads(CONFIG.read_text(encoding="utf-8"))["theme"]

    def test_statuts(self):
        for s, nom in ((hb.CONFORME, "green"), (hb.A_VERIFIER, "orange"), (hb.ANOMALIE, "red"),
                       (hb.INFORMATION, "blue")):
            self.assertEqual(self.theme[f"{nom}Color"].upper(), s.couleur.upper(), nom)
            self.assertEqual(self.theme[f"{nom}TextColor"].upper(), s.texte.upper(), nom)

    def test_textes_et_encre(self):
        self.assertEqual(self.theme["primaryColor"].upper(), hb.ENCRE.upper())
        self.assertEqual(self.theme["textColor"].upper(), hb.TEXTE.upper())
        self.assertEqual(self.theme["backgroundColor"].upper(), hb.FOND.upper())
        self.assertEqual(self.theme["grayTextColor"].upper(), hb.TEXTE_SECONDAIRE.upper())

    def test_rose_reserve_aux_boutons(self):
        # le rose n'est ni la couleur principale de Streamlit (onglets, pastilles…) ni une couleur de graphique
        self.assertNotEqual(self.theme["primaryColor"].upper(), hb.ACTION.upper())
        self.assertNotIn(hb.ACTION.upper(), [c.upper() for c in self.theme["chartCategoricalColors"]])
        self.assertIn("var(--lec-action)", hb.CSS)


class SeuilsDuTaux(unittest.TestCase):
    def test_seuils(self):
        self.assertEqual(ui.couleur_taux(1.0), "green")
        self.assertEqual(ui.couleur_taux(0.99), "green")
        self.assertEqual(ui.couleur_taux(0.985), "orange")
        self.assertEqual(ui.couleur_taux(0.95), "orange")
        self.assertEqual(ui.couleur_taux(0.949), "red")
        self.assertEqual(ui.couleur_taux(0.0), "red")

    def test_seuils_reglables(self):
        self.assertIs(ui.statut_taux(0.9, conforme=0.9, a_verifier=0.8), hb.CONFORME)
        self.assertIs(ui.statut_taux(0.85, conforme=0.9, a_verifier=0.8), hb.A_VERIFIER)


class IconeAvecLaCouleur(unittest.TestCase):
    def test_etiquette(self):
        self.assertEqual(ui.etiquette("green", "aucun"), "✓ aucun")
        self.assertEqual(ui.etiquette("orange", "3 absent(s)"), "⚠ 3 absent(s)")
        self.assertEqual(ui.etiquette("red", "12 kg"), "✕ 12 kg")
        self.assertEqual(ui.etiquette("blue", "note"), "ℹ note")
        self.assertEqual(ui.etiquette("gray", "12 au registre"), "12 au registre")

    def test_chaque_statut_a_icone_et_libelle(self):
        for s in (hb.CONFORME, hb.A_VERIFIER, hb.ANOMALIE, hb.INFORMATION):
            self.assertTrue(s.icone and s.libelle, s)


class ContrasteWCAG(unittest.TestCase):
    """Texte normal : au moins 4,5:1 sur le fond de page, les cartes blanches et la barre latérale."""
    FONDS = (hb.FOND, "#FFFFFF", "#FBFBFC")

    def test_textes(self):
        textes = [hb.TEXTE, hb.TEXTE_SECONDAIRE, hb.ENCRE] + [s.texte for s in hb.STATUTS.values()]
        for t in textes:
            for f in self.FONDS:
                self.assertGreaterEqual(contraste(t, f), 4.5, f"{t} sur {f}")

    def test_ancien_gris_insuffisant(self):
        # trace de la correction : l'ancien gris des pastilles (#9A9EB5) n'atteignait pas 4,5:1
        self.assertLess(contraste("#9A9EB5", hb.FOND), 4.5)


if __name__ == "__main__":
    unittest.main()
