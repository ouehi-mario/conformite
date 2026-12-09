"""Lecture des classeurs Excel (openpyxl) : classeur OceanTrace, registre, fichiers de livraison.

Sources acceptées :
  - un classeur OceanTrace (.xlsm/.xlsx) contenant les feuilles « Registre » et « Livraison » ;
  - ou les fichiers sources : le registre (feuille « Par planteur ») et les fichiers
    de livraison (un par lot, tableau « Tableau1 »), comme le fait Power Query.

Les fichiers ne sont jamais modifiés : tout est lu depuis des octets."""

from __future__ import annotations

import io
import warnings

import openpyxl
import pandas as pd

from traca.domaine.codes import _norm_header, _texte, clean_code
from traca.domaine.colonnes import AIRES, CODES_PLANTEUR, NOMS
from traca.domaine.livraisons import prepare_livraison
from traca.domaine.registre import _agreger_plantations, _est_par_plantation, prepare_registre

# Les mises en forme conditionnelles étendues ne nous concernent pas (lecture seule).
warnings.filterwarnings("ignore", message="Conditional Formatting extension", module="openpyxl")


def _table_frame(ws, ref: str | None) -> pd.DataFrame:
    rows = list(ws[ref] if ref else ws.iter_rows())
    values = [[c.value for c in r] for r in rows]
    values = [v for v in values if any(x is not None for x in v)]
    if not values:
        return pd.DataFrame()
    header = [str(h).strip() if h is not None else f"col{i}" for i, h in enumerate(values[0])]
    return pd.DataFrame(values[1:], columns=header)


def _read_sheet(wb, names: list[str], table: str | None = None) -> pd.DataFrame:
    by_norm = {_norm_header(ws.title): ws for ws in wb.worksheets}
    ws = next((by_norm[_norm_header(n)] for n in names if _norm_header(n) in by_norm), None)
    if ws is None and table:
        ws = next((w for w in wb.worksheets if table in w.tables), None)
    if ws is None:
        raise ValueError(f"Feuille introuvable : {' / '.join(names)}")
    ref = None
    if table and table in ws.tables:
        ref = ws.tables[table].ref
    elif len(ws.tables) == 1:
        ref = next(iter(ws.tables.values())).ref
    return _table_frame(ws, ref)


def load_oceantrace(data: bytes) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Classeur OceanTrace complet (feuilles Registre + Livraison)."""
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=False)
    reg = _read_sheet(wb, ["Registre", "Par planteur"], "Par_planteur")
    liv = _read_sheet(wb, ["Livraison"], "OCEAN")
    return prepare_registre(reg), prepare_livraison(liv)


def sheet_names(data: bytes) -> list[str]:
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
    names = list(wb.sheetnames)
    wb.close()
    return names


def _entete(ws) -> list[str]:
    return [_norm_header(c) for c in next(ws.iter_rows(max_row=1, values_only=True), ())]


def _noms_du_classeur(wb) -> dict[str, str]:
    """Noms des producteurs pris dans une autre feuille (ex. « Per farmer » : Farmer Code + Nom Producteur)."""
    noms: dict[str, str] = {}
    for ws in wb.worksheets:
        head = _entete(ws)
        ic = next((i for i, h in enumerate(head) if h in CODES_PLANTEUR), None)
        iname = next((i for i, h in enumerate(head) if h in NOMS), None)
        if ic is None or iname is None:
            continue
        for row in ws.iter_rows(min_row=2, values_only=True):
            if len(row) > max(ic, iname):
                code, nom = clean_code(row[ic]), _texte(row[iname])
                if code and nom:
                    noms.setdefault(code, nom)
    return noms


def default_registre_sheet(names: list[str]) -> str:
    """Feuille proposée par défaut : « par planteur » / « Registre », sinon la première."""
    for want in ("par planteur", "registre", "per farmer", "per farm"):
        for n in names:
            if _norm_header(n) == want:
                return n
    return names[0]


def looks_like_registre(data: bytes) -> bool:
    """Vrai si une feuille du classeur a un en-tête de registre (Code planteur / farmer id + surface)."""
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
    try:
        for ws in wb.worksheets:
            head = set(_entete(ws))
            if head & CODES_PLANTEUR and head & AIRES:
                return True
        return False
    finally:
        wb.close()


def load_registre_file(data: bytes, sheet: str | None = None) -> pd.DataFrame:
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    if sheet is None:
        sheet = default_registre_sheet(wb.sheetnames)
    ws = wb[sheet]
    ref = None
    if "Par_planteur" in ws.tables:
        ref = ws.tables["Par_planteur"].ref
    elif len(ws.tables) == 1:
        ref = next(iter(ws.tables.values())).ref
    raw = _table_frame(ws, ref)
    heads = {_norm_header(c) for c in raw.columns}
    if heads & CODES_PLANTEUR and not heads & AIRES:
        # feuille « par producteur » sans surfaces (ex. « Per farmer ») : surfaces prises dans la
        # feuille par plantation du même classeur, s'il y en a une
        autre = next((w for w in wb.worksheets if w is not ws
                      and set(_entete(w)) & CODES_PLANTEUR and set(_entete(w)) & AIRES), None)
        if autre is not None:
            ws, raw = autre, _table_frame(autre, None)
    if _est_par_plantation(raw):
        raw = _agreger_plantations(raw)
        noms = _noms_du_classeur(wb)
        if noms:
            manquants = raw["Producteur"].isna() | (raw["Producteur"].astype("string").str.strip() == "")
            raw.loc[manquants, "Producteur"] = raw.loc[manquants, "Code planteur"].map(
                lambda c: noms.get(clean_code(c), pd.NA))
    reg = prepare_registre(raw)
    if reg.empty:
        entetes = ", ".join(str(c) for c in raw.columns[:12]) or "aucun"
        raise ValueError(f"La feuille « {sheet} » ne contient pas de registre exploitable "
                         f"(colonne « Code planteur » ou « farmer id » introuvable ou vide). "
                         f"En-têtes trouvés : {entetes}")
    return reg


def load_livraison_files(files: list[tuple[str, bytes]]) -> pd.DataFrame:
    """Concatène les fichiers de livraison (format OCEAN « Tableau1 » ou « Fiche Livraison »).
    Chaque fichier est lu et renommé séparément : on peut mélanger les deux formats."""
    frames, ignores, sans_code = [], [], []
    for name, data in files:
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        ws = next((w for w in wb.worksheets if "Tableau1" in w.tables), None)
        if ws is None:  # sinon : la feuille dont l'en-tête contient un code planteur
            ws = next((w for w in wb.worksheets
                       if any(_norm_header(c.value) in ("farmer_id", "code planteur") for c in w[1])),
                      wb.worksheets[0])
        ref = ws.tables["Tableau1"].ref if "Tableau1" in ws.tables else None
        df = _table_frame(ws, ref)
        if df.empty:
            ignores.append(f"{name} (vide)")
            continue
        df.insert(0, "Source.Name", name)
        liv = prepare_livraison(df)
        sans_code += liv.attrs.get("sans_code", [])
        if liv.empty:
            ignores.append(f"{name} (colonnes non reconnues)")
            continue
        frames.append(liv)
    if not frames:
        raise ValueError("Aucune donnée de livraison reconnue dans les fichiers fournis"
                         + (f" : {', '.join(ignores)}" if ignores else "."))
    out = pd.concat(frames, ignore_index=True)
    out.attrs["ignores"] = ignores
    out.attrs["sans_code"] = sans_code
    return out
