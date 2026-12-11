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
from traca.domaine.colonnes import AIRES, CODES_PLANTEUR, LIV_COLS, NOMS
from traca.domaine.livraisons import prepare_livraison
from traca.domaine.registre import _agreger_plantations, _est_par_plantation, prepare_registre

# Les mises en forme conditionnelles étendues ne nous concernent pas (lecture seule).
warnings.filterwarnings("ignore", message="Conditional Formatting extension", module="openpyxl")


def _table_frame(ws, ref: str | None, totaux: int = 0, entete: int = 0) -> pd.DataFrame:
    """Tableau d'une feuille (ou de la plage `ref` d'un tableau Excel). totaux : lignes de total du
    tableau, retirées ; entete : nombre de lignes au-dessus de l'en-tête. Les valeurs gardent leur type
    d'origine (un code 123 ne devient pas 123.0 à cause d'une case vide)."""
    rows = list(ws[ref] if ref else ws.iter_rows())
    if totaux:
        rows = rows[:-totaux]
    values = [[c.value for c in r] for r in rows[entete:]]
    values = [v for v in values if any(x is not None for x in v)]
    if not values:
        return pd.DataFrame()
    header = [str(h).strip() if h is not None else f"col{i}" for i, h in enumerate(values[0])]
    return pd.DataFrame(values[1:], columns=header, dtype=object)


def _ref_tableau(ws, nom: str | None = None) -> tuple[str | None, int]:
    """Plage et nombre de lignes de total du tableau `nom` (ou du seul tableau de la feuille)."""
    t = ws.tables.get(nom) if nom and nom in ws.tables else (
        next(iter(ws.tables.values())) if len(ws.tables) == 1 else None)
    return (t.ref, int(t.totalsRowCount or 0)) if t is not None else (None, 0)


def _read_sheet(wb, names: list[str], table: str | None = None) -> pd.DataFrame:
    by_norm = {_norm_header(ws.title): ws for ws in wb.worksheets}
    ws = next((by_norm[_norm_header(n)] for n in names if _norm_header(n) in by_norm), None)
    if ws is None and table:
        ws = next((w for w in wb.worksheets if table in w.tables), None)
    if ws is None:
        raise ValueError(f"Feuille introuvable : {' / '.join(names)}")
    return _table_frame(ws, *_ref_tableau(ws, table))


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
    """Feuille proposée par défaut : « par planteur » / « Registre » / « Per farmer » (nom exact, puis début
    du nom : « par planteur 25-26 »), sinon la première."""
    for exact in (True, False):
        for want in ("par planteur", "registre", "per farmer", "per farm"):
            for n in names:
                k = _norm_header(n)
                if k == want if exact else k.startswith(want + " "):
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
    raw = _table_frame(ws, *_ref_tableau(ws, "Par_planteur"))
    heads = {_norm_header(c) for c in raw.columns}
    cols_aire = [c for c in raw.columns if _norm_header(c) in AIRES]
    aires_vides = not cols_aire or all(raw[c].map(lambda v: v is None or str(v).strip() == "").all()
                                       for c in cols_aire)
    if heads & CODES_PLANTEUR and aires_vides:
        # feuille « par producteur » sans surfaces (colonne absente ou vide, ex. « par planteur » pas encore
        # rempli) : surfaces prises dans la feuille par plantation du même classeur, s'il y en a une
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


# Colonnes qui font reconnaître une feuille de livraison (nom exact) : un code planteur ou plantation,
# un poids, et un lot ou une date. Les exports de l'application (colonne « Au registre ») sont écartés.
_LIV_CODES = {_norm_header(c) for k in ("farmer_id", "farm_id") for c in LIV_COLS[k]}
_LIV_POIDS = {_norm_header(c) for c in LIV_COLS["poids"]}
_LIV_LOT_DATE = {_norm_header(c) for k in ("lot", "date") for c in LIV_COLS[k]}
_EXPORT_APPLI = {"au registre"}


def _ligne_entete_livraison(ws, max_lignes: int = 10) -> int | None:
    """Indice (0 = 1re ligne) de la ligne d'en-tête d'une feuille de livraison, None si ce n'en est pas une."""
    for i, row in enumerate(ws.iter_rows(max_row=max_lignes, values_only=True)):
        head = {_norm_header(c) for c in row if c is not None}
        if head & _LIV_CODES and head & _LIV_POIDS and head & _LIV_LOT_DATE:
            return None if head & _EXPORT_APPLI else i
    return None


def _feuilles_livraison(wb) -> list[pd.DataFrame]:
    """Toutes les feuilles de livraison d'un classeur (tableau « Tableau1 » en priorité)."""
    frames = []
    for ws in wb.worksheets:
        if "Tableau1" in ws.tables:
            frames.append(_table_frame(ws, *_ref_tableau(ws, "Tableau1")))
            continue
        i = _ligne_entete_livraison(ws)
        if i is None:
            continue
        ref, totaux = _ref_tableau(ws)
        frames.append(_table_frame(ws, ref, totaux) if ref and i == 0 else _table_frame(ws, None, entete=i))
    return [f for f in frames if not f.empty]


def load_livraison_files(files: list[tuple[str, bytes]]) -> pd.DataFrame:
    """Concatène les fichiers de livraison (format OCEAN « Tableau1 » ou « Fiche Livraison »).
    Chaque feuille est lue et renommée séparément : on peut mélanger les deux formats. Un fichier
    illisible ou sans feuille de livraison est écarté (liv.attrs["ignores"]) sans bloquer les autres."""
    frames, ignores, sans_code = [], [], []
    for name, data in files:
        try:
            wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        except Exception as exc:  # noqa: BLE001 - fichier abîmé ou pas un classeur Excel
            ignores.append(f"{name} (illisible : {type(exc).__name__})")
            continue
        feuilles = _feuilles_livraison(wb)
        if not feuilles:
            ignores.append(f"{name} (aucune feuille de livraison : colonnes code, poids et lot/date "
                           "attendues)")
            continue
        for df in feuilles:
            if "Source.Name" in df.columns:  # fichier compilé : le fichier d'origine est déjà indiqué
                df["Source.Name"] = df["Source.Name"].where(df["Source.Name"].notna(), name)
            else:
                df.insert(0, "Source.Name", name)
            liv = prepare_livraison(df)
            sans_code += liv.attrs.get("sans_code", [])
            if not liv.empty:
                frames.append(liv)
    if not frames:
        raise ValueError("Aucune donnée de livraison reconnue dans les fichiers fournis"
                         + (f" : {', '.join(ignores)}" if ignores else "."))
    out = pd.concat(frames, ignore_index=True)
    out.attrs["ignores"] = ignores
    out.attrs["sans_code"] = sans_code
    return out
