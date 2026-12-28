from __future__ import annotations

import csv
import io
from typing import Any


def _clean_headers(values: list[Any]) -> list[str]:
    headers = [str(value or "").strip() for value in values]
    if not headers or any(not header for header in headers):
        raise ValueError("ملف CSV يحتوي على اسم عمود فارغ.")
    if len(set(headers)) != len(headers):
        raise ValueError("ملف CSV يحتوي على أسماء أعمدة مكررة.")
    return headers


def read_table(content: bytes, filename: str) -> tuple[list[str], list[dict[str, str]]]:
    name = filename.lower()
    if name.endswith((".xlsx", ".xls")):
        import pandas as pd

        df = pd.read_excel(io.BytesIO(content)).fillna("")
        headers = _clean_headers(list(df.columns))
        rows = [
            {headers[index]: ("" if value is None else str(value).strip()) for index, value in enumerate(row)}
            for row in df.to_numpy()
        ]
        return headers, rows

    text = content.decode("utf-8-sig")
    sample = text[:4096]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    headers = _clean_headers(list(reader.fieldnames or []))
    rows = []
    for row in reader:
        cleaned = {
            str(key).strip(): (value or "").strip()
            for key, value in row.items()
            if key is not None
        }
        if None in row:
            raise ValueError("يوجد صف يحتوي على أعمدة أكثر من رأس الملف.")
        rows.append(cleaned)
    return headers, rows


def require_columns(
    headers: list[str],
    required: list[str],
    *,
    row_index: int | None = None,
) -> list[dict[str, Any]]:
    missing = [column for column in required if column not in headers]
    if not missing:
        return []
    location = "عمود" if row_index is None else f"صف {row_index}"
    return [{
        "message_ar": f"عمود مطلوب غير موجود ({', '.join(missing)}) — تحقق من رؤوس الأعمدة",
        "column": missing[0],
        "row": row_index,
        "location": location,
    }]
