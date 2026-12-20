"""Réglages de la version Django.

Les règles métier sont celles de l'application Streamlit (dossier « traca » à la racine du projet) : seule
l'interface change. Aucune base de données : les fichiers chargés sont gardés sur le disque, dans un dossier
propre à chaque navigateur (django_traca/espaces, exclu de git), et la session est un cookie signé.

Variables d'environnement (facultatives) :
  TRACA_SECRET_KEY  clé secrète (sinon une clé est créée dans django_traca/.cle_secrete) ;
  TRACA_DEBUG=1     mode développement (pages d'erreur détaillées) ;
  TRACA_HOTES       noms d'hôte autorisés, séparés par des virgules (défaut : 127.0.0.1,localhost) ;
  TRACA_CAMPAGNE    campagne affichée, ex. « 2026-2027 » (sinon calculée : elle commence en octobre).
"""

import os
import secrets
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent        # django_traca/
RACINE = BASE_DIR.parent                                 # projet : traca/, static/, app.py…
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))                      # règles métier partagées avec Streamlit


def _cle_secrete() -> str:
    if os.environ.get("TRACA_SECRET_KEY"):
        return os.environ["TRACA_SECRET_KEY"]
    fichier = BASE_DIR / ".cle_secrete"
    if not fichier.exists():
        fichier.write_text(secrets.token_urlsafe(50), encoding="utf-8")
    return fichier.read_text(encoding="utf-8").strip()


SECRET_KEY = _cle_secrete()
DEBUG = os.environ.get("TRACA_DEBUG") == "1"
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("TRACA_HOTES", "127.0.0.1,localhost").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "interface",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "site_traca.urls"
WSGI_APPLICATION = "site_traca.wsgi.application"

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.messages.context_processors.messages",
        "interface.contexte.commun",
    ]},
}]

DATABASES = {}  # pas de base de données

# Session : un cookie signé qui ne contient que l'identifiant de l'espace de travail (jamais dans l'URL).
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 7 * 24 * 3600
MESSAGE_STORAGE = "django.contrib.messages.storage.cookie.CookieStorage"

# Sécurité des en-têtes
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
if not DEBUG and os.environ.get("TRACA_HTTPS") == "1":  # derrière HTTPS : cookies sécurisés
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True

# Imports de fichiers : 50 Mo au plus par fichier (vérifié aussi dans interface/espace.py)
TRACA_TAILLE_MAX = 50 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 50_000   # tableaux à cocher (rattachement : une case par parcelle)
DOSSIER_ESPACES = BASE_DIR / "espaces"

LANGUAGE_CODE = "fr"
TIME_ZONE = "Africa/Abidjan"
USE_I18N = True
USE_TZ = False

STATIC_URL = "/static/"
STATICFILES_DIRS = [RACINE / "static"]   # logo et image partagés avec Streamlit
STATIC_ROOT = BASE_DIR / "collecte_static"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGGING = {  # aucune donnée personnelle journalisée : seulement les erreurs du serveur
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"django": {"handlers": ["console"], "level": "WARNING"}},
}
