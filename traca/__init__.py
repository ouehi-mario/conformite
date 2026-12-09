"""Traçabilité cacao : registre des planteurs, livraisons, suivi.

Couches (les dépendances vont toujours vers le domaine) :
  domaine/         règles métier pures (pandas seulement : ni Excel, ni Streamlit, ni fichiers)
  infrastructure/  lecture/écriture Excel (openpyxl), fichiers du poste, saisies JSON
  application/     cas d'usage appelés par les écrans
  presentation/    pages Streamlit et fenêtre Tkinter"""
