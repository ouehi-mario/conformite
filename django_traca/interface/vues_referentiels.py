"""Pages Registre RA (GMR) et Registre Fairtrade : feuilles d'origine restituées sans modification."""

from __future__ import annotations

from pathlib import Path

from django.shortcuts import render

from traca.application import fairtrade as cas_ft
from traca.application import gmr as cas_gmr

from . import calculs
from .affichage import fichier, onglets, tableau
from .commun import erreur, manque
from .espace import espace_de


def _feuilles(request, role: str, cas, intro: str, montre: list[str], libelle_export: str, suffixe: str):
    esp = espace_de(request)
    if not esp.a(role):
        return manque(request, [{"ra": "le référentiel RA (GMR, annexe S13)",
                                 "ft": "le registre Fairtrade"}[role]], montre)
    nom = esp.nom(role)
    if request.GET.get("telecharger"):
        contenu = calculs.memo("extraire", role, esp.empreinte(role), calcul=lambda: cas.extraire_feuilles(esp.octets(role)))
        return fichier(contenu, f"{Path(nom).stem} - {suffixe}.xlsx")
    try:
        feuilles = list(calculs.memo("feuilles_origine", role, esp.empreinte(role),
                                     calcul=lambda: cas.lire_feuilles_origine(esp.octets(role))).values())
    except Exception as exc:  # noqa: BLE001
        return erreur(request, "Lecture impossible", str(exc))
    choisi, liens = onglets(request, [f.titre for f in feuilles])
    f = feuilles[choisi]
    q = request.GET.get("q", "").strip()
    t = f.tableau
    if q and len(t):
        t = t[t.apply(lambda r: r.astype("string").str.contains(q, case=False, regex=False).fillna(False).any(),
                      axis=1).astype(bool)]
    au_dessus = None
    if not f.groupes and len(f.au_dessus):
        au_dessus = tableau(f.au_dessus, taille=0)
    return render(request, "interface/feuilles.html", {
        "intro": intro, "nom": nom, "onglets": liens, "feuille": f, "q": q,
        "groupes": [(g, str(c).splitlines()[0][:40]) for c, g in (f.groupes or {}).items()],
        "au_dessus": au_dessus, "table": tableau(t, request, index="Ligne"),
        "nb_total": len(f.tableau), "nb_colonnes": t.shape[1], "libelle_export": libelle_export,
        "noms_feuilles": ", ".join(f"« {x.titre} »" for x in feuilles)})


def gmr(request):
    return _feuilles(request, "ra", cas_gmr,
                     "Registre des membres du groupe Rainforest Alliance (GMR, annexe S13) : onglets « 1. l'exploitation "
                     "agricole », « 2. produit agricole certifié » et « 3. unité agricole », affichés tels quels.",
                     ["les trois onglets du registre RA, tels qu'ils ont été transmis ;",
                      "une recherche dans toutes les cellules, avec le numéro de ligne Excel ;",
                      "la copie exacte des trois feuilles, à télécharger."],
                     "Télécharger les 3 feuilles d'origine (Excel)", "feuilles 1-2-3")


def fairtrade(request):
    return _feuilles(request, "ft", cas_ft,
                     "Registre Fairtrade : onglets « Producteurs » et « Plantations », affichés tels quels.",
                     ["les onglets « Producteurs » et « Plantations », tels qu'ils ont été transmis ;",
                      "une recherche dans toutes les cellules, avec le numéro de ligne Excel ;",
                      "la copie exacte des deux feuilles, à télécharger."],
                     "Télécharger les 2 feuilles d'origine (Excel)", "feuilles")
