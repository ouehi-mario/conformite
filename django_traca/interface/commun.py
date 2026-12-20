"""Écrans communs : fichiers à charger avant d'ouvrir une page, erreur de lecture."""

from django.shortcuts import render


def manque(request, manques: list[str], montre: list[str] | None = None, exemple_livraison: bool = False):
    """« Cette page vous montrera… » + les fichiers à charger, avec le lien vers « Fichiers de la campagne »."""
    return render(request, "interface/manque.html", {"manques": manques, "montre": montre or [],
                                                     "exemple_livraison": exemple_livraison})


def erreur(request, titre: str, texte: str):
    return render(request, "interface/erreur.html", {"titre_erreur": titre, "texte": texte})
