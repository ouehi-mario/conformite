"""Classeur registre « par plantation » / « par planteur » (openpyxl) : lecture des plantations,
écriture des valeurs regroupées dans « par planteur » et de la feuille « Anomalies »."""

from __future__ import annotations

import unicodedata

import openpyxl
from openpyxl.styles import Font, PatternFill

from traca.domaine.regroupement import Anomalie, Regroupement, clean_id

SHEET_SRC = "par plantation"
SHEET_DST = "par planteur"
# noms de feuille acceptés (sans tenir compte des majuscules, accents ni espaces autour)
SHEET_SRC_NOMS = (SHEET_SRC, "Per farm")
SHEET_DST_NOMS = (SHEET_DST, "Per farmer")
# colonne du nom du producteur dans « par planteur » (lue seulement, jamais écrite)
NOM_COLS = ("Producer Name", "Farmer Name", "Nom Producteur", "Producteur", "Nom et Prénoms", "Nom")

# en-têtes acceptés (le premier sert dans les messages d'erreur)
SRC_COLS = {
    "producer": ("Code Producteur", "Farmer Code"),
    "plantation": ("Code Plantation", "Farm Code"),
    "area": ("Aire (Ha)", "Area (Ha)"),
    "gender": ("Genre", "Gender"),
    "section": ("Section",),
    "yield": ("Rendement moyen (kg/ha)", "Average Yield (kg/ha)"),
    "estimation": ("Estimation moyenne (kg)", "Average Estimation (kg)"),
    "certification": ("Certification",),
    "warehouse": ("Nom entrepot", "Nom entrep", "Warehouse Name"),
    "coop": ("Cooperative/Group Name",),
    "country": ("Pays", "Country"),
    "type": ("Type",),
}

DST_COLS = {
    "id": ("farmer id", "Farmer Code", "Code Producteur", "Code planteur"),
    "area": ("Total Area (Ha)",),
    "gender": ("Gender",),
    "section": ("Section",),
    "nb": ("#nb farms", "#farms", "#plantations"),
    "yield": ("Average Yield (kg/ha)",),
    "estimation": ("Estimation (kg)",),
    "certification": ("Certification",),
    "warehouse": ("Warehouse Name",),
    "coop": ("Cooperative/Group Name",),
    "country": ("Country",),
    "type": ("Type",),
}


def norm(text):
    """Normalise un en-tête : minuscules, sans accents, sans espaces superflus."""
    if text is None:
        return ""
    text = str(text).replace("�", "e")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.lower().split())


def find_sheet(sheetnames, wanted):
    """Nom réel de la feuille, sans tenir compte des majuscules, accents ni espaces autour
    (« par plantation » trouve aussi «  par plantation » ou « Par Plantation »).
    wanted : un nom, ou plusieurs noms acceptés (essayés dans l'ordre)."""
    for nom in ((wanted,) if isinstance(wanted, str) else wanted):
        trouve = next((n for n in sheetnames if norm(n) == norm(nom)), None)
        if trouve is not None:
            return trouve
    return None


def _noms(noms) -> str:
    return " / ".join(f"« {n} »" for n in noms)


def find_col(headers, *candidates):
    """Retourne l'index (0-based) de la 1re colonne dont l'en-tête correspond."""
    normed = [norm(h) for h in headers]
    for cand in candidates:
        c = norm(cand)
        if c in normed:
            return normed.index(c)
    for cand in candidates:  # correspondance partielle
        c = norm(cand)
        for i, h in enumerate(normed):
            if h.startswith(c):
                return i
    return None


class ClasseurPlanteurs:
    """Classeur ouvert, avec les feuilles et colonnes repérées."""

    def __init__(self, source):
        self.wb = openpyxl.load_workbook(source)
        src_name = find_sheet(self.wb.sheetnames, SHEET_SRC_NOMS)
        dst_name = find_sheet(self.wb.sheetnames, SHEET_DST_NOMS)
        if src_name is None or dst_name is None:
            manque = [_noms(n) for n, t in ((SHEET_SRC_NOMS, src_name), (SHEET_DST_NOMS, dst_name)) if t is None]
            raise ValueError(f"Le classeur doit contenir les feuilles {_noms(SHEET_SRC_NOMS)} et "
                             f"{_noms(SHEET_DST_NOMS)} (introuvable : {', '.join(manque)}). Feuilles présentes : "
                             + ", ".join(f"« {n} »" for n in self.wb.sheetnames))
        self.src, self.dst = self.wb[src_name], self.wb[dst_name]
        src_headers = [c.value for c in self.src[1]]
        dst_headers = [c.value for c in self.dst[1]]
        self.sc = {k: find_col(src_headers, *v) for k, v in SRC_COLS.items()}
        self.dc = {k: find_col(dst_headers, *v) for k, v in DST_COLS.items()}
        for k in ("producer", "area", "estimation"):
            if self.sc[k] is None:
                raise ValueError(f"Colonne introuvable dans « {SHEET_SRC} » : {SRC_COLS[k][0]}")
        if self.dc["id"] is None:
            raise ValueError(f"Colonne « farmer id » introuvable dans « {dst_name} »")
        self.nom_col = find_col(dst_headers, *NOM_COLS)
        if self.nom_col is None:
            self.nom_col = 1  # colonne B, comme dans le modèle
        # Colonnes à remplir absentes de « par planteur » (ex. feuille « Per farmer » ne contenant que
        # le code et le nom) : ajoutées après la dernière colonne ayant un en-tête.
        self.colonnes_ajoutees: list[str] = []
        derniere = max((i for i, h in enumerate(dst_headers) if h not in (None, "")), default=-1)
        for key, cands in DST_COLS.items():
            if self.dc[key] is None:
                derniere += 1
                self.dst.cell(1, derniere + 1, cands[0]).font = Font(bold=True)
                self.dc[key] = derniere
                self.colonnes_ajoutees.append(cands[0])

    def plantations(self) -> list[tuple[int, dict]]:
        """Lignes de « par plantation » : (numéro de ligne, {clé: valeur}) ; seules les colonnes
        trouvées sont présentes dans le dictionnaire."""
        out = []
        cols = {k: i for k, i in self.sc.items() if i is not None}
        for r_idx, row in enumerate(self.src.iter_rows(min_row=2, values_only=True), start=2):
            if row is None or all(v is None for v in row):
                continue
            out.append((r_idx, {k: row[i] for k, i in cols.items()}))
        return out

    def planteurs(self) -> list[tuple[int, str, str]]:
        """Lignes de « par planteur » ayant un code : (numéro de ligne, code, nom du producteur)."""
        out = []
        for r_idx in range(2, self.dst.max_row + 1):
            pid = clean_id(self.dst.cell(r_idx, self.dc["id"] + 1).value)
            if pid:
                out.append((r_idx, pid, str(self.dst.cell(r_idx, self.nom_col + 1).value or "")))
        return out

    def ecrire_planteurs(self, regroupement: Regroupement) -> tuple[int, int]:
        """Écrit les valeurs regroupées dans « par planteur ». Renvoie (remplis, sans plantation)."""
        filled, missing = 0, 0
        for r_idx, pid, _nom in self.planteurs():
            data = regroupement.synthese.get(pid)
            if data is None:
                missing += 1
                continue
            for key, col in self.dc.items():
                if key == "id" or col is None:
                    continue
                cell = self.dst.cell(r_idx, col + 1, data.get(key))
                if key == "area":
                    cell.number_format = "0.0000"
                elif key in ("estimation", "yield"):
                    cell.number_format = "#,##0.00"
            filled += 1
        return filled, missing

    def ecrire_anomalies(self, anomalies: list[Anomalie]) -> None:
        wb = self.wb
        if "Anomalies" in wb.sheetnames:
            del wb["Anomalies"]
        an = wb.create_sheet("Anomalies")
        an.append(["Type d'anomalie", "Code producteur", "Détail", "Remarque"])
        for c in an[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="C0504D")
        for a in anomalies:
            an.append(list(a))
        for col, w in zip("ABCD", (45, 16, 110, 30)):
            an.column_dimensions[col].width = w
        an.freeze_panes = "A2"
        an.auto_filter.ref = an.dimensions

    def enregistrer(self, destination) -> None:
        self.wb.save(destination)
