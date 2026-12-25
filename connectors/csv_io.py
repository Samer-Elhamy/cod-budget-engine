from __future__ import annotations

import csv
import io
from typing import Any


def read_table(content: bytes, filename: str) -> tuple[list[str], list[dict[str, str]]]:
    name = filename.lower()
    if name.endswith(".xlsx") or name.endswith(".xls"):
        import pandas as pd

        df = pd.read_excel(io.BytesIO(content))
        df = df.fillna("")
        headers = [str(c) for c in df.columns]
        rows = [dict(zip(headers, (str(v) for v in row))) for row in df.to_numpy()]
        return headers, rows

    text = content.decode("utf-8-sig")
    sample = text[:4096]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    headers = list(reader.fieldnames or [])
    rows = [{k: (v or "").strip() for k, v in row.items()} for row in reader]
    return headers, rows


def require_columns(
    headers: list[str],
    required: list[str],
    *,
    row_index: int | None = None,
) -> list[dict[str, Any]]:
    missing = [c for c in required if c not in headers]
    if not missing:
        return []
    loc = f"عمود" if row_index is None else f"صف {row_index}"
    return [
        {
            "message_ar": f"عمود مطلوب غير موجود ({', '.join(missing)}) — تحقق من رؤوس الأعمدة",
            "column": missing[0],
            "row": row_index,
            "location": loc,
        }
    ]