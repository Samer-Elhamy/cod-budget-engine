"""Prompt compression via structured summarization."""

from __future__ import annotations

import json
from typing import Any


def compress_messages(messages: list[dict[str, Any]], max_rows: int = 12) -> tuple[list[dict[str, Any]], int]:
    """Drop irrelevant rows from embedded JSON state blobs; return compression token estimate."""
    out: list[dict[str, Any]] = []
    saved_chars = 0
    for msg in messages:
        content = msg.get("content", "")
        if isinstance(content, str) and content.strip().startswith("{"):
            try:
                obj = json.loads(content)
                if isinstance(obj, dict) and "weekly_metrics" in obj:
                    wm = obj.get("weekly_metrics") or []
                    if isinstance(wm, list) and len(wm) > max_rows:
                        saved_chars += sum(len(json.dumps(r)) for r in wm[max_rows:])
                        obj = {**obj, "weekly_metrics": wm[-max_rows:]}
                if isinstance(obj, dict) and "ad_sets" in obj:
                    ads = obj.get("ad_sets") or []
                    if isinstance(ads, list) and len(ads) > max_rows:
                        saved_chars += sum(len(json.dumps(r)) for r in ads[max_rows:])
                        obj = {**obj, "ad_sets": ads[:max_rows]}
                content = json.dumps(obj, ensure_ascii=False)
            except json.JSONDecodeError:
                pass
        out.append({**msg, "content": content})
    tokens_est = max(0, saved_chars // 4)
    return out, tokens_est