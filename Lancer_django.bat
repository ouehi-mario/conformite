@echo off
rem Version Django de l'application : http://127.0.0.1:8000 (la version Streamlit reste Lancer_streamlit.bat)
cd /d "%~dp0"
if not exist .venv (
  python -m venv .venv
)
.venv\Scripts\python -c "import django" 2>nul || .venv\Scripts\python -m pip install -r requirements-django.txt
start "" http://127.0.0.1:8000/
.venv\Scripts\python django_traca\manage.py runserver 127.0.0.1:8000 --insecure
pause
