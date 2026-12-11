"""Noms de colonnes acceptés pour le registre et les livraisons, et renommage vers les noms internes."""

from __future__ import annotations

import pandas as pd

from traca.domaine.codes import _norm_header

REG_COLS = {
    "code": ["Code planteur", "farmer id", "Code Producteur", "Farmer Code"],
    "nom": ["Producteur", "Producer Name", "Farmer Name", "Nom Producteur", "Nom et Prénoms"],
    "aire": ["Aire total (ha)", "Total Area (Ha)", "Aire (Ha)", "Area (Ha)", "Area(ha)", "Aire(ha)"],
    "genre": ["Genre", "Gender"],
    "section": ["Section"],
    "nb_plantations": ["#plantations", "#nb farms", "#farms"],
    "rdt_moyen": ["Rendement moyen (kg/ha)", "Average Yield (kg/ha)"],
    "estimation": ["Estimation (Kg)", "Estimation moyenne (kg)", "Average Estimation (kg)"],
    "rdt_max": ["Rendement Maximum (Kg/Ha)"],
    "estimation_max": ["Estimation Maximum (Kg)"],
}
# Noms acceptés : format OCEAN (anglais) puis format « Fiche Livraison » (français)
LIV_COLS = {
    "fichier": ["Source.Name"],
    "coop": ["Cooperative Name", "Coopérative", "Cooperative"],
    "lot": ["Export lot N°/Connaissement", "Export lot", "N° du lot", "N° lot", "Lot"],
    "date": ["Date of purchase from cooperative", "Date Livraison", "Date de livraison", "Date"],
    "certification": ["Certification"],
    "farmer_id": ["Farmer_ID", "Code Planteur", "Code producteur"],
    "farm_id": ["Farm_ID", "Code Plantation", "Farm Code"],
    "poids": ["Net Weight (KG)", "Poids Net (kg)", "Poids net", "Poids"],
    "exportateur": ["Exporter", "Client", "Exportateur"],
    "sacs": ["Nb Sacs", "Nombre de sacs", "NBRE SACS"],
    "sacs_calcule": ["Nb Sacs (calculé)"],
}
CODES_PLANTEUR = {"code planteur", "farmer id", "code producteur", "farmer code"}
AIRES = {"aire total (ha)", "total area (ha)", "aire (ha)", "area (ha)", "area(ha)", "aire(ha)"}
CODES_PLANTATION = {"code plantation", "farm id", "farm_id", "farm code"}
NOMS = {"producteur", "producer name", "farmer name", "nom producteur", "nom et prenoms", "nom"}


def _rename(df: pd.DataFrame, mapping: dict[str, list[str]]) -> pd.DataFrame:
    normed = {_norm_header(c): c for c in df.columns}
    ren: dict = {}
    found: set[str] = set()
    # 1er passage : noms exacts ; 2e passage : début de nom. Une colonne ne sert qu'une fois.
    for exact in (True, False):
        for key, cands in mapping.items():
            if key in found:
                continue
            for cand in cands:
                n = _norm_header(cand)
                libres = {k: o for k, o in normed.items() if o not in ren}
                match = libres.get(n) if exact else next(
                    (o for k, o in libres.items() if k.startswith(n)), None)
                if match is not None:
                    ren[match] = key
                    found.add(key)
                    break
    out = df.rename(columns=ren)
    for key in mapping:
        if key not in out.columns:
            out[key] = pd.NA
    return out[list(mapping)]
