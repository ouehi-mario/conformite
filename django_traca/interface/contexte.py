"""Variables communes à toutes les pages : menu, campagne, date du jour."""

from datetime import date
from pathlib import Path

from django.urls import reverse

from traca.application import sources

from .affichage import MOIS, campagne, date_du_jour

CSS = Path(__file__).resolve().parent / "static" / "interface" / "traca.css"

# Menu : tableau de bord, fichiers, puis dans l'ordre du traitement. (nom de la vue, libellé, icône)
MENU = [
    ("", [("accueil", "Tableau de bord"), ("fichiers", "Fichiers de la campagne")]),
    ("Référentiels RA / FT", [("gmr", "Registre RA (GMR)"), ("fairtrade", "Registre Fairtrade")]),
    ("Registre OCEAN", [("conformite", "Conformité RA / FT"), ("rattachement", "Rattacher les parcelles"),
                        ("sans_parcelle", "Producteurs sans parcelle"), ("completion", "Compléter le registre"),
                        ("registre", "Registre")]),
    ("Livraisons", [("livraisons", "Livraisons"), ("controle_registre", "Contrôle registre"),
                    ("suivi_traca", "SUIVI TRACA")]),
]
TITRES = {nom: titre for _, liens in MENU for nom, titre in liens}


def periode(camp: str) -> str:
    """« 2026-2027 » → « 01 oct. 2026 → 30 sept. 2027 » (la campagne cacao commence en octobre)."""
    try:
        debut, fin = (int(x) for x in camp.split("-")[:2])
    except ValueError:
        return ""
    return f"1er {MOIS[9]} {debut} → 30 {MOIS[8]} {fin}"


def commun(request):
    actif = getattr(getattr(request, "resolver_match", None), "url_name", "")
    menu = [{"groupe": g, "liens": [{"url": reverse(n), "titre": t, "icone": n, "actif": n == actif}
                                    for n, t in liens]} for g, liens in MENU]
    aujourd_hui = date.today()
    camp = campagne(aujourd_hui)
    courte = "-".join(x[-2:] for x in camp.split("-")[:2]) if "-" in camp else camp
    return {"menu": menu, "campagne": camp, "campagne_courte": courte, "periode_campagne": periode(camp),
            "date_du_jour": date_du_jour(aujourd_hui), "titre_page": TITRES.get(actif, ""), "icone_page": actif,
            "poste_local": sources.poste_local(),
            # change à chaque modification de la feuille de style : le navigateur recharge la nouvelle
            "version_css": int(CSS.stat().st_mtime) if CSS.exists() else 0}
