"""Record/replay fixtures for deterministic offline runs."""

from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any


class ReplayStore:
    def __init__(self, base_dir: str | Path) -> None:
        self.base = Path(base_dir)
        self.base.mkdir(parents=True, exist_ok=True)

    def replay_id(
        self,
        messages: list[dict[str, Any]],
        model: str,
        tenant_id: str | None = None,
    ) -> str:
        payload = {"messages": messages, "model": model}
        tenant = tenant_id or "default"
        if tenant != "default":
            payload["tenant_id"] = tenant
        payload = json.dumps(payload, sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()[:16]

    def record_path(self, replay_id: str) -> Path:
        return self.base / f"{replay_id}.json"

    def load(self, replay_id: str) -> dict[str, Any] | None:
        path = self.record_path(replay_id)
        if not path.is_file():
            return None
        with path.open(encoding="utf-8") as f:
            return json.load(f)

    def save(self, replay_id: str, data: dict[str, Any]) -> None:
        path = self.record_path(replay_id)
        with path.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def new_run_id(self) -> str:
        return str(uuid.uuid4())
