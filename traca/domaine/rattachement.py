"""Parcelles mal rattachées dans le registre OCEAN : une ligne de « Per farm » dont le code plantation désigne
un autre planteur que son « Farmer Code » (ex. plantation « CL-0025 _P1 » rangée sous CL-0026).

Règle validée : la parcelle est rattachée au planteur de son code plantation seulement si
- ce planteur est dans « Per farmer » (une seule fois) ;
- la superficie de la parcelle concorde (± TOLERANCE_HA) avec une unité agricole de ce planteur dans le RA ;
- ses coordonnées concordent (± TOLERANCE_GPS degré) avec une unité de ce planteur dans le RA ;
- ni la superficie ni les coordonnées ne concordent avec une unité du planteur actuel.
Sinon la parcelle est « à vérifier » (motif donné). Genre et section de « Per farm » sont recopiés du planteur :
ce ne sont pas des preuves. Les codes planteurs sont comparés à un format près (CL-0025 = CL_0025).

Superficie ou GPS différents du RA : on peut, parcelle par parcelle, remplacer dans « Per farm » la superficie,
la latitude et la longitude par celles de l'unité RA du planteur du code (celle dont la superficie est la plus
proche) ; l'estimation devient rendement moyen × nouvelle superficie."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import pandas as pd

from traca.domaine.conformite import cle_format

TOLERANCE_HA = 0.05
TOLERANCE_GPS = 0.002   # degré, environ 200 m

RATTACHER = "À rattacher"
A_VERIFIER = "À vérifier"

_SUFFIXE = re.compile(r"(\s+_?P?\d*|[\s_-]+P\d+)\s*$", flags=re.I)


def producteur_du_code(code_plantation) -> str:
    """Partie « planteur » d'un code plantation : « CL-0025 _P1 » → « CL-0025 », « TH2_0001 _ » →
    « TH2_0001 », « AT_0002_P1 » → « AT_0002 », « AT_0002 » → « AT_0002 »."""
    if code_plantation is None or (isinstance(code_plantation, float) and math.isnan(code_plantation)):
        return ""
    return _SUFFIXE.sub("", str(code_plantation).strip()).strip()


def nombre(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else x


@dataclass(frozen=True)
class Unite:
    superficie: float | None
    latitude: float | None
    longitude: float | None
    identifiant: str = ""


def unites_ra(planteurs: pd.Series, superficies: pd.Series, latitudes: pd.Series,
              longitudes: pd.Series, identifiants: pd.Series | None = None) -> dict[str, list[Unite]]:
    """{clé format du planteur: ses unités agricoles du RA}."""
    out: dict[str, list[Unite]] = {}
    ids = identifiants if identifiants is not None else [""] * len(planteurs)
    for p, s, la, lo, i in zip(planteurs, superficies, latitudes, longitudes, ids):
        k = cle_format(p) if p is not None and not (isinstance(p, float) and math.isnan(p)) else ""
        if k:
            out.setdefault(k, []).append(Unite(nombre(s), nombre(la), nombre(lo),
                                               "" if i is None or pd.isna(i) else str(i).strip()))
    return out


def unite_la_plus_proche(unites: list[Unite] | None, superficie) -> Unite | None:
    """Unité du RA dont la superficie est la plus proche de celle de la parcelle (la première si inconnue)."""
    avec = [u for u in unites or [] if u.superficie is not None]
    if not avec:
        return None
    s = nombre(superficie)
    return avec[0] if s is None else min(avec, key=lambda u: abs(u.superficie - s))


def _concorde(unites: list[Unite] | None, superficie, lat, lon) -> tuple[bool | None, bool | None]:
    """(superficie concorde, GPS concorde) avec au moins une unité ; None si on ne peut pas comparer."""
    if not unites:
        return None, None
    s, la, lo = nombre(superficie), nombre(lat), nombre(lon)
    sup = None if s is None else any(u.superficie is not None and abs(u.superficie - s) <= TOLERANCE_HA
                                     for u in unites)
    avec_gps = [u for u in unites if u.latitude is not None and u.longitude is not None]
    gps = None if la is None or lo is None or not avec_gps else any(
        math.hypot(u.latitude - la, u.longitude - lo) <= TOLERANCE_GPS for u in avec_gps)
    return sup, gps


_VALEURS = {"superficie différente du RA", "GPS différent du RA"}


def _oui_non(v: bool | None) -> str:
    return "—" if v is None else ("oui" if v else "non")


def classer(parcelles: pd.DataFrame, col_planteur: str, col_plantation: str, col_superficie: str | None,
            col_lat: str | None, col_lon: str | None, planteurs: pd.Series,
            ra: dict[str, list[Unite]]) -> pd.DataFrame:
    """Parcelles mal rattachées (index de `parcelles` = ligne Excel) avec la décision proposée.
    planteurs : codes de « Per farmer » (index = ligne Excel)."""
    codes: dict[str, list] = {}
    for v in planteurs:
        k = cle_format(v) if isinstance(v, str) or not pd.isna(v) else ""
        if k:
            codes.setdefault(k, []).append(v)
    lignes = []
    for ligne, r in parcelles.iterrows():
        actuel, plantation = r[col_planteur], r[col_plantation]
        propose = producteur_du_code(plantation)
        k_act = cle_format(actuel) if isinstance(actuel, str) or not pd.isna(actuel) else ""
        k_pro = cle_format(propose) if propose else ""
        if not k_pro or k_pro == k_act:
            continue
        sup, lat, lon = (r[c] if c else None for c in (col_superficie, col_lat, col_lon))
        sup_p, gps_p = _concorde(ra.get(k_pro), sup, lat, lon)
        sup_a, gps_a = _concorde(ra.get(k_act), sup, lat, lon)
        unite = unite_la_plus_proche(ra.get(k_pro), sup)
        dans_pf = codes.get(k_pro, [])
        motifs = []
        if not dans_pf:
            motifs.append("planteur du code absent de « Per farmer »")
        elif len(dans_pf) > 1:
            motifs.append("planteur du code en double dans « Per farmer »")
        if k_pro not in ra:
            motifs.append("planteur du code absent du RA")
        else:
            if sup_p is not True:
                motifs.append("superficie différente du RA" if sup_p is False else "superficie manquante")
            if gps_p is not True:
                motifs.append("GPS différent du RA" if gps_p is False else "GPS manquant")
        if sup_a or gps_a:
            motifs.append("le planteur actuel concorde aussi avec le RA")
        lignes.append({
            "Ligne OCEAN": ligne,
            "Décision": A_VERIFIER if motifs else RATTACHER,
            "Motif": " ; ".join(motifs) if motifs else "superficie et GPS du RA concordent avec le planteur du code",
            "Code plantation": plantation,
            "Planteur actuel": actuel,
            "Planteur proposé": dans_pf[0] if len(dans_pf) == 1 else propose,
            "Superficie (ha)": nombre(sup),
            "RA proposé · superficie": _oui_non(sup_p),
            "RA proposé · GPS": _oui_non(gps_p),
            "RA actuel · superficie": _oui_non(sup_a),
            "RA actuel · GPS": _oui_non(gps_a),
            "Unité RA": unite.identifiant if unite else "",
            "RA · superficie": unite.superficie if unite else None,
            "RA · latitude": unite.latitude if unite else None,
            "RA · longitude": unite.longitude if unite else None,
            "_rattachable": len(dans_pf) == 1,
            "_remplacable": unite is not None and (sup_p is False or gps_p is False),
            # seul obstacle au rattachement : superficie ou GPS différents (remplacer par le RA le lève)
            "_seulement_valeurs": bool(motifs) and all(m in _VALEURS for m in motifs),
        })
    return pd.DataFrame(lignes, columns=["Ligne OCEAN", "Décision", "Motif", "Code plantation", "Planteur actuel",
                                         "Planteur proposé", "Superficie (ha)", "RA proposé · superficie",
                                         "RA proposé · GPS", "RA actuel · superficie", "RA actuel · GPS",
                                         "Unité RA", "RA · superficie", "RA · latitude", "RA · longitude",
                                         "_rattachable", "_remplacable", "_seulement_valeurs"])


def totaux_planteur(parcelles: pd.DataFrame, col_superficie: str | None, col_estimation: str | None) -> dict:
    """Totaux d'un planteur à partir de ses parcelles (règles validées de la complétion) : surface, nombre,
    estimation, rendement = somme des estimations ÷ somme des surfaces."""
    surf = [nombre(v) or 0.0 for v in parcelles[col_superficie]] if col_superficie else []
    est = [nombre(v) or 0.0 for v in parcelles[col_estimation]] if col_estimation else []
    s, e = round(sum(surf), 4), round(sum(est), 4)
    return {"surface": s, "nombre": len(parcelles), "estimation": e,
            "rendement": (sum(est) / sum(surf)) if surf and sum(surf) else 0.0}
