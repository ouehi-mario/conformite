"""Conformité d'un registre (OCEAN) à un référentiel (RA, Fairtrade) : présence des codes,
doublons, champs vides ou suspects.

Un code retrouvé seulement à un format près (« SOL-1 P1 » pour « SOL-1-P1 ») compte comme trouvé
(taux de conformité, fichier propre) mais il est signalé « à vérifier » (règle validée).

Plantations (règles validées), pour un planteur qui n'a qu'une plantation de chaque côté :
- « P1-X » = « P-X » ;
- « X _P1 » (ou « X _ ») d'OCEAN = « X » du référentiel, quand le référentiel écrit le code du planteur seul
  pour son unique plantation (ex. RA SCANCCB : « AT_0002 » pour « AT_0002 _P1 »). Côté OCEAN, X et son nombre
  de plantations se lisent dans les codes plantation (une parcelle rangée sous un autre Farmer Code compte
  pour X : son rattachement se corrige dans la page « Rattacher les parcelles »).

Les codes sont seulement normalisés pour la comparaison ; les valeurs d'origine sont restituées
telles quelles. Une colonne est passée sous forme de Series dont l'index est le numéro de ligne Excel."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

import pandas as pd

TROUVE = "Trouvé"
FORMAT_DIFFERENT = "Trouvé à un format près (à vérifier)"
ABSENT = "Absent du référentiel"

# Types d'anomalie (une ligne par anomalie dans le détail)
A_ABSENT = "Absent du référentiel"
A_FORMAT = "Trouvé à un format près (à vérifier)"
A_REF_SEUL = "Présent seulement dans le référentiel"
A_DOUBLON = "Doublon"
A_SUSPECT = "Champ vide ou suspect"

OCEAN, REFERENTIEL = "OCEAN", "Référentiel"


def _texte(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v)


def cle_exacte(v) -> str:
    """Comparaison exacte : espaces de début et de fin retirés, casse ignorée."""
    return _texte(v).strip().upper()


def cle_format(v) -> str:
    """Comparaison à un format près : seuls comptent les blocs de lettres et de nombres (zéros de tête
    retirés, accents ignorés), dans l'ordre. « ECA 0001 », « eca-1 », « ECA0001 » → « ECA|1 » ;
    « SOL-TAÏ-0002 P1 » et « SOL-TAI-0002-P1 » → « SOL|TAI|2|P|1 ». Les séparateurs sont conservés
    comme frontières, pour que ECA0001-11 et ECA0011-1 restent distincts."""
    sans_accents = "".join(c for c in unicodedata.normalize("NFKD", cle_exacte(v)) if not unicodedata.combining(c))
    blocs = re.findall(r"[A-Z]+|\d+", sans_accents)
    return "|".join(str(int(b)) if b.isdigit() else b for b in blocs)


_SUFFIXE_PLANTATION = re.compile(r"(\s+_?P?\d*|[\s_-]+P\d+)\s*$", flags=re.I)


def producteur_du_code(code_plantation) -> str:
    """Partie « planteur » d'un code plantation : « CL-0025 _P1 » → « CL-0025 », « TH2_0001 _ » →
    « TH2_0001 », « AT_0002_P1 » → « AT_0002 », « AT_0003 P2 » → « AT_0003 », « AT_0002 » → « AT_0002 »."""
    t = _texte(code_plantation).strip()
    return _SUFFIXE_PLANTATION.sub("", t).strip() if t else ""


def cle_plantation_unique(v) -> str:
    """Clé à un format près où « P1 » vaut « P » : « P1-UPAS-BI-003 » et « P-UPAS-BI-003 » → « P|UPAS|BI|3 ».
    À n'utiliser que pour un planteur qui a une seule plantation de chaque côté (règle validée)."""
    blocs = cle_format(v).split("|")
    garde = [b for i, b in enumerate(blocs) if not (b == "1" and i > 0 and blocs[i - 1] == "P")]
    return "|".join(garde)


def forme(v) -> str:
    """Modèle d'écriture : lettres → A, chiffres → 9 (« ECA0001-1 » → « A9999-9 »)."""
    s = _texte(v).strip()
    return re.sub(r"\d", "9", re.sub(r"[^\W\d_]+", "A", s))


def formes_usuelles(valeurs, part_min: float = 0.05) -> set[str]:
    """Modèles d'écriture qui couvrent au moins part_min des valeurs non vides."""
    formes = Counter(forme(v) for v in valeurs if _texte(v).strip())
    total = sum(formes.values())
    return {f for f, n in formes.items() if total and n / total >= part_min}


def defauts_valeur(v, usuelles: set[str]) -> list[str]:
    """Raisons pour lesquelles une valeur de code est vide ou suspecte (liste vide si elle est saine)."""
    s = _texte(v)
    if not s.strip():
        return ["Code vide"]
    motifs = []
    if not re.search(r"\d", s):
        motifs.append("Pas un code (aucun chiffre)")
    if s != s.strip():
        motifs.append("Espaces au début ou à la fin")
    if re.search(r"\s", s.strip()):
        motifs.append("Espace à l'intérieur")
    if s != s.upper():
        motifs.append("Minuscules")
    if usuelles and forme(s) not in usuelles:
        motifs.append(f"Écriture inhabituelle ({forme(s)} ; attendu {' ou '.join(sorted(usuelles))})")
    return motifs


def _lignes(idx) -> str:
    return ", ".join(str(i) for i in sorted(idx))


@dataclass
class Comparaison:
    statuts: pd.DataFrame      # une ligne par code OCEAN distinct
    anomalies: pd.DataFrame    # une ligne par anomalie
    synthese: dict


COLONNES_ANOMALIES = ["Type d'anomalie", "Côté", "Code", "Lignes OCEAN", "Code référentiel",
                      "Lignes référentiel", "Détail"]


D_FORMAT = "Compté comme trouvé ; à vérifier : même code écrit différemment"
D_P1 = ("Compté comme trouvé ; à vérifier : « P1 » d'un côté, « P » de l'autre, pour un planteur qui n'a "
        "qu'une plantation de chaque côté")
D_SEUL = ("Compté comme trouvé ; à vérifier : le référentiel écrit le code du planteur seul pour son unique "
          "plantation, pour un planteur qui n'a qu'une plantation de chaque côté")


def _seules(codes: pd.Series, parents: pd.Series) -> dict[str, str]:
    """{planteur (clé format): clé exacte de son unique plantation} pour les planteurs qui n'en ont qu'une."""
    par_parent: dict[str, set[str]] = {}
    for ligne, v in codes.items():
        k, p = cle_exacte(v), cle_format(parents.get(ligne))
        if k and p:
            par_parent.setdefault(p, set()).add(k)
    return {p: next(iter(ks)) for p, ks in par_parent.items() if len(ks) == 1}


def _uniques(codes: pd.Series, parents: pd.Series) -> dict[tuple[str, str], str]:
    """{(planteur, clé P1 = P): code} pour les planteurs qui n'ont qu'une plantation (codes distincts)."""
    return {(p, cle_plantation_unique(k)): k for p, k in _seules(codes, parents).items()}


def comparer(ocean: pd.Series, ref: pd.Series, ocean_parents: pd.Series | None = None,
             ref_parents: pd.Series | None = None) -> Comparaison:
    """Chaque code OCEAN est-il dans le référentiel ? (et l'inverse, doublons, valeurs suspectes).
    Pour des plantations, ocean_parents / ref_parents (même index que les codes) donnent le planteur de
    chaque ligne : « P1-X » et « P-X » sont alors rapprochés quand le planteur n'a qu'une plantation de
    chaque côté (trouvé à un format près)."""
    def _groupes(s: pd.Series) -> dict[str, list]:
        g: dict[str, list] = {}
        for ligne, v in s.items():
            k = cle_exacte(v)
            if k:
                g.setdefault(k, []).append(ligne)
        return g

    g_oc, g_ref = _groupes(ocean), _groupes(ref)
    ref_par_format: dict[str, list[str]] = {}
    for k in g_ref:
        ref_par_format.setdefault(cle_format(k), []).append(k)
    par_parent = ocean_parents is not None and ref_parents is not None
    oc_uniques = {v: cle for cle, v in _uniques(ocean, ocean_parents).items()} if par_parent else {}
    ref_uniques = _uniques(ref, ref_parents) if par_parent else {}
    # planteur X d'un code OCEAN = partie planteur du code plantation (« CL-0025 _P1 » → CL-0025), même si la
    # ligne est rangée sous un autre Farmer Code (parcelle mal rattachée : page « Rattacher les parcelles »)
    oc_seules = {k: x for x, k in _seules(ocean, ocean.map(producteur_du_code)).items()} if par_parent else {}
    ref_seules = _seules(ref, ref_parents) if par_parent else {}

    lignes_statut, anomalies = [], []
    trouves_ref = set()
    for k, lignes in g_oc.items():
        brut = _texte(ocean.loc[lignes[0]])
        detail = D_FORMAT
        if k in g_ref:
            statut, k_ref = TROUVE, k
        elif cle_format(k) in ref_par_format:
            statut, k_ref = FORMAT_DIFFERENT, ref_par_format[cle_format(k)][0]
        elif k in oc_uniques and oc_uniques[k] in ref_uniques:
            statut, k_ref, detail = FORMAT_DIFFERENT, ref_uniques[oc_uniques[k]], D_P1
        elif (k in oc_seules and oc_seules[k] in ref_seules
              and cle_format(ref_seules[oc_seules[k]]) == oc_seules[k]):
            # « X _P1 » (planteur X, une seule plantation) = « X » du référentiel (son unique unité)
            statut, k_ref, detail = FORMAT_DIFFERENT, ref_seules[oc_seules[k]], D_SEUL
        else:
            statut, k_ref = ABSENT, None
        if k_ref:
            trouves_ref.add(k_ref)
        brut_ref = _texte(ref.loc[g_ref[k_ref][0]]) if k_ref else ""
        lignes_ref = _lignes(g_ref[k_ref]) if k_ref else ""
        lignes_statut.append({"Code OCEAN": brut, "Lignes OCEAN": _lignes(lignes), "Statut": statut,
                              "Code référentiel": brut_ref, "Lignes référentiel": lignes_ref})
        if statut == ABSENT:
            anomalies.append([A_ABSENT, OCEAN, brut, _lignes(lignes), "", "", ""])
        elif statut == FORMAT_DIFFERENT:
            anomalies.append([A_FORMAT, OCEAN, brut, _lignes(lignes), brut_ref, lignes_ref, detail])

    # Codes OCEAN trouvés à un format près : leur code référentiel n'est pas « seulement dans le référentiel ».
    ref_seuls = [k for k in g_ref if k not in trouves_ref]
    for k in ref_seuls:
        anomalies.append([A_REF_SEUL, REFERENTIEL, _texte(ref.loc[g_ref[k][0]]), "", "",
                          _lignes(g_ref[k]), "Pour information"])

    doublons = {OCEAN: 0, REFERENTIEL: 0}
    for cote, g, s in ((OCEAN, g_oc, ocean), (REFERENTIEL, g_ref, ref)):
        for k, lignes in g.items():
            if len(lignes) > 1:
                doublons[cote] += 1
                l_oc, l_ref = (_lignes(lignes), "") if cote == OCEAN else ("", _lignes(lignes))
                anomalies.append([A_DOUBLON, cote, _texte(s.loc[lignes[0]]), l_oc, "", l_ref,
                                  f"{len(lignes)} occurrences"])

    suspects = {OCEAN: 0, REFERENTIEL: 0}
    for cote, s in ((OCEAN, ocean), (REFERENTIEL, ref)):
        usuelles = formes_usuelles(s.tolist())
        for ligne, v in s.items():
            motifs = defauts_valeur(v, usuelles)
            if motifs:
                suspects[cote] += 1
                l_oc, l_ref = (str(ligne), "") if cote == OCEAN else ("", str(ligne))
                anomalies.append([A_SUSPECT, cote, _texte(v), l_oc, "", l_ref, " ; ".join(motifs)])

    statuts = pd.DataFrame(lignes_statut, columns=["Code OCEAN", "Lignes OCEAN", "Statut",
                                                   "Code référentiel", "Lignes référentiel"])
    n = len(g_oc)
    nb = statuts["Statut"].value_counts()
    exacts, format_pres = int(nb.get(TROUVE, 0)), int(nb.get(FORMAT_DIFFERENT, 0))
    synthese = {
        "Lignes OCEAN": len(ocean), "Codes OCEAN distincts": n,
        "Trouvés": exacts + format_pres, "Trouvés exactement": exacts,
        "Trouvés à un format près": format_pres,
        "Absents du référentiel": int(nb.get(ABSENT, 0)),
        "Lignes référentiel": len(ref), "Codes référentiel distincts": len(g_ref),
        "Seulement dans le référentiel": len(ref_seuls),
        "Codes en doublon OCEAN": doublons[OCEAN], "Codes en doublon référentiel": doublons[REFERENTIEL],
        "Valeurs vides ou suspectes OCEAN": suspects[OCEAN],
        "Valeurs vides ou suspectes référentiel": suspects[REFERENTIEL],
        # trouvés exactement + à un format près (ceux-ci restent à vérifier)
        "Taux de conformité": ((exacts + format_pres) / n) if n else 0.0,
    }
    return Comparaison(statuts, pd.DataFrame(anomalies, columns=COLONNES_ANOMALIES), synthese)


def codes_absents(comp: Comparaison) -> set[str]:
    """Codes OCEAN (clé exacte) absents du référentiel."""
    st = comp.statuts
    return {cle_exacte(c) for c in st.loc[st["Statut"] == ABSENT, "Code OCEAN"]}


def planteurs_absents(planteurs: pd.DataFrame, col_code: str, absents: dict[str, set[str]],
                      parents: pd.Series | None = None) -> pd.DataFrame:
    """Lignes d'origine des planteurs OCEAN absents de TOUS les référentiels donnés (à la fois).
    absents : {référentiel: clés exactes absentes} ; parents : code planteur de chaque plantation OCEAN.
    Colonnes : ligne Excel, colonnes d'origine, « Absent de » (ex. « RA et FT »), nombre de plantations."""
    communs = set.intersection(*map(set, absents.values())) if absents else set()
    cles = planteurs[col_code].map(cle_exacte)
    out = planteurs[cles.isin(communs)].copy()
    cles = cles[out.index]
    out["Absent de"] = " et ".join(absents)
    if parents is not None:
        nb = Counter(cle_exacte(v) for v in parents)
        out["Plantations dans OCEAN"] = [nb.get(k, 0) for k in cles]
    out.index.name = "Ligne OCEAN"
    return out.reset_index()


MOTIF_SANS_PLANTATION = "Sans plantation dans OCEAN"
MOTIF_PLANTATIONS_ABSENTES = "Toutes ses plantations sont absentes du référentiel"


def retraits_registre(planteurs: pd.DataFrame, col_code: str, absents: set[str], motif_absent: str,
                      parents: pd.Series, plantations_absentes: set[int] | None = None
                      ) -> tuple[pd.DataFrame, list[int]]:
    """Ce qu'il faut retirer du registre OCEAN pour n'y garder que ce qui est dans le référentiel.

    1. les planteurs absents des référentiels (clés exactes `absents`) et leurs plantations ;
    2. les plantations absentes des référentiels (`plantations_absentes` : lignes Excel de « Per farm ») ;
    3. parmi les planteurs restants, ceux qui n'ont plus aucune plantation (chaque planteur gardé doit en avoir).
    planteurs : onglet des planteurs (index = ligne Excel) ; parents : code planteur de chaque plantation
    (index = ligne Excel). Renvoie (retraits : lignes d'origine + « Motif du retrait », lignes de plantations)."""
    cles = planteurs[col_code].map(cle_exacte)
    cles_parents = parents.map(cle_exacte)
    retire_absent = cles.isin(absents)
    retirees = set(cles_parents[cles_parents.isin(set(cles[retire_absent]))].index)
    retirees |= set(plantations_absentes or ()) & set(cles_parents.index)
    restantes = set(cles_parents.drop(sorted(retirees)))
    avaient = set(cles_parents)
    sans_plantation = ~retire_absent & ~cles.isin(restantes)
    out = planteurs[retire_absent | sans_plantation].copy()
    out["Motif du retrait"] = [motif_absent if retire_absent[i] else
                               MOTIF_PLANTATIONS_ABSENTES if cles[i] in avaient else MOTIF_SANS_PLANTATION
                               for i in out.index]
    out.index.name = "Ligne OCEAN"
    return out.reset_index(), sorted(retirees)


def comparer_nombres(ocean_parents: pd.Series, ref_parents: pd.Series) -> pd.DataFrame:
    """Nombre de plantations par planteur, OCEAN contre référentiel (seulement les écarts).
    Chaque Series contient le code planteur de chaque ligne de plantation."""
    def _compte(s: pd.Series) -> dict[str, tuple[str, int]]:
        c: dict[str, list] = {}
        for v in s:
            k = cle_exacte(v)
            if k:
                c.setdefault(k, [_texte(v), 0])[1] += 1
        return {k: (b, n) for k, (b, n) in c.items()}

    c_oc, c_ref = _compte(ocean_parents), _compte(ref_parents)
    lignes = []
    for k in sorted(set(c_oc) | set(c_ref)):
        n_oc, n_ref = c_oc.get(k, ("", 0))[1], c_ref.get(k, ("", 0))[1]
        if n_oc != n_ref:
            lignes.append({"Code planteur": (c_oc.get(k) or c_ref.get(k))[0],
                           "Plantations OCEAN": n_oc, "Unités référentiel": n_ref, "Écart": n_oc - n_ref})
    return pd.DataFrame(lignes, columns=["Code planteur", "Plantations OCEAN", "Unités référentiel", "Écart"])
