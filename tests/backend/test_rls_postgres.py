from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlmodel import Session, select

from backend.app.models import (
    AuditLog, ChangelogEntry, Recommendation, RecommendationStatus,
    Store, StoreMembership, Tenant, User, UserRole, WeeklyPlan,
)


@pytest.mark.postgres
def test_postgres_rls_denies_cross_tenant_reads_and_writes_and_audit_mutation() -> None:
    url = os.environ.get("DATABASE_URL", "")
    if not url.startswith("postgresql"):
        pytest.skip("DATABASE_URL postgres غير متاح")
    engine = create_engine(url)

    with engine.connect() as connection:
        role = connection.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).one()
        assert role.rolsuper is False
        assert role.rolbypassrls is False

    tenant_a = Tenant(name="RLS A", slug=f"rls-a-{uuid.uuid4().hex[:8]}")
    tenant_b = Tenant(name="RLS B", slug=f"rls-b-{uuid.uuid4().hex[:8]}")
    user_a = User(
        email=f"rls-a-{uuid.uuid4().hex}@example.com",
        hashed_password="test-hash",
        role=UserRole.store_owner,
    )

    # Trusted provisioning identity creates fixtures in FK order.
    with Session(engine, expire_on_commit=False) as session:
        session.execute(text(
            "SELECT set_config('app.user_id','system',true), "
            "set_config('app.is_admin','true',true), set_config('app.tenant_id','',true)"
        ))
        session.add_all([tenant_a, tenant_b, user_a])
        session.flush()

        store_a = Store(
            tenant_id=tenant_a.id, name="A", slug=f"rls-store-a-{uuid.uuid4().hex[:8]}",
        )
        store_a_other = Store(
            tenant_id=tenant_a.id, name="A-other",
            slug=f"rls-store-a-other-{uuid.uuid4().hex[:8]}",
        )
        store_b = Store(
            tenant_id=tenant_b.id, name="B", slug=f"rls-store-b-{uuid.uuid4().hex[:8]}",
        )
        session.add_all([store_a, store_a_other, store_b])
        session.flush()

        rec_a = Recommendation(
            tenant_id=tenant_a.id, store_id=store_a.id, week_start="2026-12-21",
            ad_set_id="A-1", status=RecommendationStatus.pending, payload={"budget": 10},
        )
        rec_a_other = Recommendation(
            tenant_id=tenant_a.id, store_id=store_a_other.id, week_start="2026-12-21",
            ad_set_id="A-other-1", status=RecommendationStatus.pending,
            payload={"budget": 15},
        )
        rec_b = Recommendation(
            tenant_id=tenant_b.id, store_id=store_b.id, week_start="2026-12-21",
            ad_set_id="B-1", status=RecommendationStatus.pending, payload={"budget": 20},
        )
        audit = AuditLog(
            tenant_id=tenant_a.id, store_id=store_a.id, user_id=user_a.id,
            action="test.insert", resource_type="test", resource_id="rls-test",
        )
        changelog = ChangelogEntry(
            tenant_id=tenant_a.id, store_id=store_a.id, user_id=user_a.id,
            action="test.insert", summary_ar="سجل اختبار", details={"immutable": True},
        )
        session.add(StoreMembership(
            tenant_id=tenant_a.id, store_id=store_a.id, user_id=user_a.id,
            role=UserRole.store_owner,
        ))
        session.add_all([rec_a, rec_a_other, rec_b, audit, changelog])
        session.commit()

    with Session(engine) as session:
        session.execute(text(
            "SELECT set_config('app.user_id', :uid, true), "
            "set_config('app.is_admin','false',true), "
            "set_config('app.tenant_id', :tid, true)"
        ), {"uid": str(user_a.id), "tid": str(tenant_a.id)})
        visible_stores = set(session.exec(select(Store.id)).all())
        visible_recommendations = set(session.exec(select(Recommendation.id)).all())
        assert store_a.id in visible_stores
        assert store_a_other.id not in visible_stores
        assert store_b.id not in visible_stores
        assert rec_a.id in visible_recommendations
        assert rec_a_other.id not in visible_recommendations
        assert rec_b.id not in visible_recommendations
        assert session.get(Recommendation, rec_a_other.id) is None
        assert session.get(Recommendation, rec_b.id) is None

    with pytest.raises(Exception):
        with Session(engine) as session:
            session.execute(text(
                "SELECT set_config('app.user_id', :uid, true), "
                "set_config('app.is_admin','false',true), "
                "set_config('app.tenant_id', :tid, true)"
            ), {"uid": str(user_a.id), "tid": str(tenant_a.id)})
            session.add(WeeklyPlan(
                tenant_id=tenant_a.id, store_id=store_a_other.id,
                week_start="2026-12-21", decision={"attempt": "cross-store"},
            ))
            session.flush()

    with pytest.raises(Exception):
        with Session(engine) as session:
            session.execute(text(
                "SELECT set_config('app.user_id', :uid, true), "
                "set_config('app.is_admin','false',true), "
                "set_config('app.tenant_id', :tid, true)"
            ), {"uid": str(user_a.id), "tid": str(tenant_a.id)})
            session.add(WeeklyPlan(
                tenant_id=tenant_b.id, store_id=store_b.id,
                week_start="2026-12-21", decision={"attempt": "cross-tenant"},
            ))
            session.flush()

    with engine.connect() as connection:
        transaction = connection.begin()
        connection.execute(text(
            "SELECT set_config('app.user_id','system',true), "
            "set_config('app.is_admin','true',true), set_config('app.tenant_id','',true)"
        ))
        with pytest.raises(Exception):
            connection.execute(
                text("UPDATE auditlog SET action='tampered' WHERE id=:id"),
                {"id": audit.id},
            )
        transaction.rollback()

    # Transaction-local RLS identity must not bleed into the next pooled transaction.
    with engine.connect() as connection:
        transaction = connection.begin()
        connection.execute(text(
            "SELECT set_config('app.user_id', :uid, true), "
            "set_config('app.is_admin','false',true), "
            "set_config('app.tenant_id', :tid, true)"
        ), {"uid": str(user_a.id), "tid": str(tenant_a.id)})
        assert connection.execute(
            text("SELECT current_setting('app.user_id', true)")
        ).scalar_one() == str(user_a.id)
        transaction.commit()

        transaction = connection.begin()
        assert connection.execute(
            text("SELECT COALESCE(current_setting('app.user_id', true), '')")
        ).scalar_one() == ""
        assert connection.execute(
            text("SELECT COALESCE(current_setting('app.tenant_id', true), '')")
        ).scalar_one() == ""
        transaction.rollback()

    with engine.connect() as connection:
        policies = connection.execute(text(
            "SELECT c.relname, c.relforcerowsecurity, p.polname "
            "FROM pg_class c JOIN pg_policy p ON p.polrelid=c.oid "
            "WHERE c.relname IN ('store','recommendation','auditlog')"
        )).fetchall()
        assert len(policies) >= 3
        assert all(row.relforcerowsecurity for row in policies)
