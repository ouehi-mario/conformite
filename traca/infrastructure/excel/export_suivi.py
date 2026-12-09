"""Export Excel du suivi des livraisons (une feuille par vue)."""

from __future__ import annotations

import io

import pandas as pd


def to_excel(result: dict[str, pd.DataFrame]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for sheet, key in (("Suivi planteurs", "planteurs"), ("Lots", "lots"),
                           ("Sections", "sections"), ("Anomalies", "anomalies"),
                           ("Evolution", "daily")):
            df = result[key]
            df.to_excel(xw, sheet_name=sheet, index=False)
            ws = xw.sheets[sheet]
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            for col in ws.columns:
                width = max(len(str(c.value or "")) for c in col[:200])
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)
    return buf.getvalue()
