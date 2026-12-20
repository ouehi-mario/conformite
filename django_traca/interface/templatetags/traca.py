"""Filtres des gabarits : **gras** dans les textes, adresse de la page avec un paramètre changé, choix multiples,
icônes (SVG dessinés ici : aucune police ni service extérieur)."""

import re

from django import template
from django.utils.html import conditional_escape
from django.utils.safestring import mark_safe

register = template.Library()

# Icônes au trait (24 × 24, couleur du texte)
ICONES = {
    "accueil": '<path d="M3.3 19a9 9 0 1 1 17.4 0"/><path d="m12 14 4-4"/><circle cx="12" cy="14" r="1.2"/>',
    "fichiers": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
                '<path d="M12 16v-5"/><path d="m9.5 13.5 2.5-2.5 2.5 2.5"/>',
    "gmr": '<path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.5 19 2c1 2 2 4.2 2 8 0 5.5-4.8 10-10 10Z"/>'
           '<path d="M2 21c0-3 1.9-5.4 5.1-6"/>',
    "fairtrade": '<circle cx="12" cy="9" r="6"/><path d="m8.6 14 -1.6 7.5 5-3 5 3-1.6-7.5"/>',
    "conformite": '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V2.8h6V4"/><path d="m9 13 2 2 4-4"/>',
    "rattachement": '<path d="M4 8h14l-3-3"/><path d="M20 16H6l3 3"/>',
    "sans_parcelle": '<circle cx="9" cy="8" r="4"/><path d="M2 21a7 7 0 0 1 14 0"/><path d="M17 11h5"/>',
    "completion": '<path d="M4 6h11M4 12h11M4 18h7"/><path d="M18 15v6M15 18h6"/>',
    "registre": '<circle cx="9" cy="8" r="4"/><path d="M2 21a7 7 0 0 1 14 0"/><path d="M16 4.2a4 4 0 0 1 0 7.6"/>'
                '<path d="M22 21a7 7 0 0 0-4-6.3"/>',
    "livraisons": '<path d="M2 6h12v10H2z"/><path d="M14 10h4l3 3v3h-7"/><circle cx="6.5" cy="18" r="2"/>'
                  '<circle cx="17" cy="18" r="2"/>',
    "controle_registre": '<circle cx="10" cy="8" r="4"/><path d="M3 21a7 7 0 0 1 10-6.3"/>'
                         '<circle cx="17.5" cy="17.5" r="2.5"/><path d="m21 21-1.7-1.7"/>',
    "suivi_traca": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M3 15h18M9 4v16"/>',
    "actualiser": '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
    "pdf": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>'
           '<path d="M8 13h8M8 17h5"/>',
    "telecharger": '<path d="M12 4v11"/><path d="m7 10 5 5 5-5"/><path d="M5 20h14"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "calendrier": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "poids": '<path d="M5.5 8h13l2 12h-17z"/><circle cx="12" cy="5" r="2"/>',
    "plante": '<path d="M12 21v-9"/><path d="M12 12C12 8 9 6 5 6c0 4 3 6 7 6Z"/><path d="M12 10c0-3 2.5-5 6-5 0 3.5-2.5 5-6 5Z"/>',
    "interdit": '<circle cx="12" cy="12" r="9"/><path d="m5.7 5.7 12.6 12.6"/>',
    "alerte": '<path d="M12 3 2 20.5h20z"/><path d="M12 10v4.5M12 17.5h.01"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/>',
    "ok": '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    "graphique": '<path d="M5 20V11M11 20V5M17 20v-6M3 20h18"/>',
    "eclair": '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
    "poste": '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
    "cadenas": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "camion": '<path d="M2 6h12v10H2z"/><path d="M14 10h4l3 3v3h-7"/><circle cx="6.5" cy="18" r="2"/>'
              '<circle cx="17" cy="18" r="2"/>',
}
# Icône par défaut d'un indicateur, selon son statut
ICONE_STATUT = {"green": "ok", "orange": "alerte", "red": "interdit", "blue": "info", "gray": "graphique"}


@register.simple_tag
def icone(nom: str, taille: int = 20):
    corps = ICONES.get(nom) or ICONES["info"]
    return mark_safe(f'<svg class="ico" width="{taille}" height="{taille}" viewBox="0 0 24 24" fill="none" '
                     f'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
                     f'aria-hidden="true" focusable="false">{corps}</svg>')


@register.filter
def icone_statut(statut: str) -> str:
    return ICONE_STATUT.get(statut, "graphique")


@register.filter
def gras(texte: str):
    """Échappe le texte puis transforme **…** en <strong>…</strong>."""
    sur = conditional_escape(str(texte))
    return mark_safe(re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", str(sur)))


@register.simple_tag
def url_avec(request, **params):
    """Adresse de la page courante (filtres gardés) avec des paramètres ajoutés ou remplacés."""
    q = request.GET.copy()
    for k, v in params.items():
        q[k] = v
    return "?" + q.urlencode()


@register.filter
def dans(valeur, liste) -> bool:
    return valeur in (liste or [])


@register.filter
def options_choix(options, choisis) -> list[dict]:
    """Options d'une liste à choix multiple : textes, ou dictionnaires {i|valeur, libelle, coche}."""
    choisis = {str(c) for c in (choisis or [])}
    out = []
    for o in options or []:
        if isinstance(o, dict):
            valeur = str(o.get("valeur", o.get("i", "")))
            out.append({"valeur": valeur, "libelle": o.get("libelle", valeur),
                        "coche": o.get("coche", valeur in choisis)})
        else:
            out.append({"valeur": str(o), "libelle": str(o), "coche": str(o) in choisis})
    return out
