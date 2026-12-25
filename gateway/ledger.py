"""Append-only per-tenant JSONL ledger."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class Ledger:
    def __init__(self, base_dir: str | Path) -> None:
        self.base = Path(base_dir)
        self.base.mkdir(parents=True, exist_ok=True)

    def _path(self, tenant_id: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in tenant_id)
        return self.base / f"{safe}.jsonl"

    def append(self, tenant_id: str, record: dict[str, Any]) -> None:
        path = self._path(tenant_id or "default")
        row = {
            **record,
            "ts": datetime.now(UTC).isoformat(),
            "tenant_id": tenant_id or "default",
        }
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")