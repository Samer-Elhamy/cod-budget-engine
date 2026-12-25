"""In-flight request deduplication (concurrent only)."""

from __future__ import annotations

import threading
from typing import Any, Callable


class DedupePool:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._inflight: dict[str, dict[str, Any]] = {}

    def run_once(self, key: str, fn: Callable[[], Any]) -> Any:
        with self._lock:
            if key in self._inflight:
                entry = self._inflight[key]
                is_leader = False
            else:
                entry = {"event": threading.Event(), "result": None, "error": None}
                self._inflight[key] = entry
                is_leader = True
        if is_leader:
            try:
                entry["result"] = fn()
            except Exception as exc:
                entry["error"] = exc
            finally:
                entry["event"].set()
                with self._lock:
                    self._inflight.pop(key, None)
        else:
            entry["event"].wait(timeout=120)
        if entry.get("error"):
            raise entry["error"]
        return entry["result"]