"""Regroupement des plantations par planteur (remplissage de la feuille « par planteur »).

Pour chaque planteur on regroupe toutes ses plantations :
  - surface        = somme des surfaces
  - estimation     = somme des estimations
  - nb             = nombre de plantations
  - rendement      = estimation totale / surface totale
  - genre, section, certification, entrepôt, coopérative, pays, type = règle de conflit

Règles pures : les plantations arrivent sous forme de dictionnaires (clé -> valeur), sans Excel.
"""

from __future__ import annotations

from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field

RULE_DOMINANT = "Dominante (plus grande surface)"
RULE_ALL = "Toutes les valeurs (A / B)"
RULE_RA = "FT/RA si au moins une plantation FT/RA"

# clés d'une plantation (dictionnaire fourni par la lecture du classeur)
CLES_PLANTATION = ("producer", "plantation", "area", "gender", "section", "yield", "estimation",
                   "certification", "warehouse", "coop", "country", "type")

Anomalie = tuple[str, str, str, str]  # (type, code producteur, détail, remarque)


def clean_id(value):
    return str(value).strip().upper() if value is not None else ""


def to_float(value):
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(",", ".").replace(" ", ""))
    except ValueError:
        return 0.0


def pick(values_areas, rule):
    """values_areas : liste de (valeur, surface). Applique la règle de conflit."""
    vals = [(v, a) for v, a in values_areas if v not in (None, "")]
    if not vals:
        return None
    distinct = list(OrderedDict.fromkeys(v for v, _ in vals))
    if len(distinct) == 1:
        return distinct[0]
    if rule == RULE_ALL:
        return " / ".join(str(v) for v in distinct)
    if rule == RULE_RA:
        return "FT/RA" if any("RA" in str(v).upper() for v in distinct) else distinct[0]
    # dominante : valeur ayant la plus grande surface cumulée
    tot = defaultdict(float)
    for v, a in vals:
        tot[v] += a
    return max(distinct, key=lambda v: tot[v])


@dataclass
class Regroupement:
    groupes: dict[str, list[dict]] = field(default_factory=dict)   # code -> plantations
    synthese: dict[str, dict] = field(default_factory=dict)        # code -> valeurs du planteur
    anomalies: list[Anomalie] = field(default_factory=list)

    @property
    def nb_plantations(self) -> int:
        return sum(len(g) for g in self.groupes.values())


def regrouper_plantations(plantations: list[tuple[int, dict]], section_rule: str = RULE_DOMINANT,
                          cert_rule: str = RULE_DOMINANT) -> Regroupement:
    """plantations : liste de (numéro de ligne, dictionnaire des CLES_PLANTATION)."""
    groups: dict[str, list[dict]] = defaultdict(list)
    anomalies: list[Anomalie] = []
    seen_plantations: dict[str, int] = defaultdict(int)
    for r_idx, row in plantations:
        raw_id = row.get("producer")
        pid = clean_id(raw_id)
        if not pid:
            anomalies.append(("Plantation sans code producteur", "", f"ligne {r_idx}", ""))
            continue
        if raw_id != pid:
            anomalies.append(("Code producteur avec espaces/minuscules (corrigé)", pid,
                              f"ligne {r_idx}", repr(raw_id)))
        groups[pid].append(row)
        if "plantation" in row:
            seen_plantations[clean_id(row["plantation"])] += 1
    for code, n in seen_plantations.items():
        if n > 1:
            anomalies.append(("Code plantation en double", code.split("-")[0], code, f"{n} lignes"))

    summary = {}
    for pid, rows in groups.items():
        area = sum(to_float(r.get("area")) for r in rows)
        est = sum(to_float(r.get("estimation")) for r in rows)
        res = {"area": round(area, 4), "estimation": round(est, 4), "nb": len(rows)}
        if area > 0:
            res["yield"] = round(est / area, 2)
        else:
            res["yield"] = rows[0].get("yield")
        for key, rule in (("gender", RULE_DOMINANT), ("section", section_rule),
                          ("certification", cert_rule), ("warehouse", RULE_DOMINANT),
                          ("coop", RULE_DOMINANT), ("country", RULE_DOMINANT),
                          ("type", RULE_DOMINANT)):
            pairs = [(r.get(key), to_float(r.get("area"))) for r in rows]
            distinct = list(OrderedDict.fromkeys(v for v, _ in pairs if v not in (None, "")))
            res[key] = pick(pairs, rule)
            if len(distinct) > 1:
                detail = "; ".join(
                    f"{r.get('plantation')}={r.get(key)} ({to_float(r.get('area'))} ha)"
                    for r in rows)
                anomalies.append((f"Valeurs différentes pour « {key} »", pid, detail,
                                  f"retenu : {res[key]}"))
        summary[pid] = res
    return Regroupement(dict(groups), summary, anomalies)


def controler_planteurs(planteurs: list[tuple[int, str, str]], regroupement: Regroupement) -> list[Anomalie]:
    """planteurs : lignes de la feuille « par planteur » (numéro de ligne, code, nom).
    Signale les planteurs sans plantation et les producteurs absents de la feuille."""
    anomalies: list[Anomalie] = []
    presents = set()
    for r_idx, pid, nom in planteurs:
        presents.add(pid)
        if pid not in regroupement.synthese:
            anomalies.append(("Planteur sans plantation", pid, nom, f"ligne {r_idx}"))
    for pid, rows in regroupement.groupes.items():
        if pid not in presents:
            anomalies.append(("Producteur absent de « par planteur »", pid, f"{len(rows)} plantation(s)", ""))
    return anomalies
