from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter

from backend.app.api.deps import CurrentUser
from backend.app.core.config import settings

router = APIRouter(prefix="/experiments", tags=["experiments"])


@router.get("")
def list_experiments(_user: CurrentUser) -> dict:
    root = Path(settings.EXPERIMENTS_DIR)
    summary_path = root / "results" / "summary.json"
    summary = {}
    if summary_path.is_file():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    plots = []
    plots_dir = root / "results" / "plots"
    if plots_dir.is_dir():
        plots = [f"/static/experiments/{p.name}" for p in plots_dir.glob("*.png")]
    return {"summary": summary, "plots": plots}