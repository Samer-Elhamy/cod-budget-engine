from __future__ import annotations

import os

import pytest


@pytest.mark.postgres
def test_rls_policies_applied_on_postgres() -> None:
    url = os.environ.get("DATABASE_URL", "")
    if not url.startswith("postgresql"):
        pytest.skip("DATABASE_URL postgres غير متاح محليًا")
    from sqlalchemy import create_engine, inspect, text

    engine = create_engine(url)
    insp = inspect(engine)
    if "store" not in insp.get_table_names():
        pytest.skip("schema not migrated")
    with engine.connect() as conn:
        r = conn.execute(
            text(
                "SELECT polname FROM pg_policy p JOIN pg_class c ON p.polrelid = c.oid WHERE c.relname = 'store'"
            )
        ).fetchall()
    assert any(row[0] == "tenant_isolation" for row in r)