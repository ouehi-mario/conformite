"""Version Django (dossier django_traca) : mêmes couleurs et mêmes nombres que la version Streamlit, imports
refusés, pages accessibles sans fichier. Sautés si Django n'est pas installé."""

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
DJANGO = importlib.util.find_spec("django") is not None

if DJANGO:
    sys.path.insert(0, str(RACINE / "django_traca"))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "site_traca.settings")
    os.environ.setdefault("TRACA_HOTES", "testserver")
    import django
    django.setup()
    from django.test import Client, override_settings

    from interface import affichage
    from interface.espace import FichierRefuse, verifier


@unittest.skipUnless(DJANGO, "Django n'est pas installé (requirements-django.txt)")
class TestDjango(unittest.TestCase):
    def test_memes_couleurs_que_streamlit(self):
        from traca.presentation.streamlit import habillage as hb
        from traca.presentation.streamlit import ui
        for nom in ("CONFORME", "A_VERIFIER", "ANOMALIE", "INFORMATION", "NEUTRE"):
            a, b = getattr(affichage, nom), getattr(hb, nom)
            self.assertEqual((a.couleur, a.texte, a.icone, a.libelle, a.nom),
                             (b.couleur, b.texte, b.icone, b.libelle, b.nom), nom)
        self.assertEqual((affichage.SEUIL_CONFORME, affichage.SEUIL_A_VERIFIER),
                         (ui.SEUIL_CONFORME, ui.SEUIL_A_VERIFIER))
        css = (RACINE / "django_traca/interface/static/interface/traca.css").read_text(encoding="utf-8")
        for couleur in (hb.ENCRE, hb.TEXTE, hb.FOND, hb.CONFORME.texte,
                        hb.A_VERIFIER.texte, hb.ANOMALIE.texte, hb.INFORMATION.texte):
            self.assertIn(couleur, css)

    def test_boutons_roses_lisibles(self):
        """Texte blanc des boutons d'action : contraste WCAG AA (≥ 4,5:1) sur les deux teintes du dégradé."""
        import re
        css = (RACINE / "django_traca/interface/static/interface/traca.css").read_text(encoding="utf-8")

        def luminance(h):
            c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
            return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
        for var in ("--action", "--action-fin", "--action-survol"):
            couleur = re.search(rf"{var}:\s*(#[0-9A-Fa-f]{{6}})", css).group(1)
            self.assertGreaterEqual(1.05 / (luminance(couleur) + 0.05), 4.5, var)

    def test_memes_nombres_que_streamlit(self):
        from traca.presentation.streamlit import format as f
        for n, dec in ((3842, 0), (1234567.891, 2), (0.5, 1), (None, 0), (float("nan"), 0)):
            self.assertEqual(affichage.fmt(n, dec), f.fmt(n, dec))
        self.assertEqual(affichage.pct(0.714), f.pct(0.714))

    def test_imports_refuses(self):
        with self.assertRaises(FichierRefuse):
            verifier("registre.csv", b"PK\x03\x04")
        with self.assertRaises(FichierRefuse):
            verifier("registre.xlsx", b"pas un classeur")
        verifier("registre.xlsm", b"PK\x03\x04reste")  # accepté

    def test_pages_sans_fichier(self):
        with tempfile.TemporaryDirectory() as d, override_settings(DOSSIER_ESPACES=Path(d)):
            c = Client()
            for url in ("/", "/fichiers/", "/gmr/", "/fairtrade/", "/conformite/", "/rattachement/",
                        "/sans-parcelle/", "/completion/", "/registre/", "/livraisons/", "/controle-registre/",
                        "/suivi-traca/"):
                r = c.get(url)
                self.assertEqual(r.status_code, 200, url)
            self.assertIn("Fichiers à charger", c.get("/livraisons/").content.decode())
            self.assertNotIn("session=", c.get("/").content.decode())  # identifiant jamais dans l'URL
            r = Client(enforce_csrf_checks=True).post("/fichiers/", {"action": "oublier", "role": "ocean"})
            self.assertEqual(r.status_code, 403)  # formulaire sans jeton CSRF : refusé


if __name__ == "__main__":
    unittest.main()
