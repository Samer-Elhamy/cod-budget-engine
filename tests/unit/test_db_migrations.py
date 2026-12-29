from __future__ import annotations

from pathlib import Path

from backend.app.core import db


def test_init_db_runs_alembic_head_instead_of_create_all(monkeypatch):
    captured = {}

    def fake_upgrade(config, revision):
        captured["config"] = config
        captured["revision"] = revision

    monkeypatch.setattr(db.command, "upgrade", fake_upgrade)
    db.init_db()

    assert captured["revision"] == "head"
    assert Path(captured["config"].config_file_name).name == "alembic.ini"
