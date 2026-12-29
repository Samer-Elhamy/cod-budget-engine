from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlmodel import Session, SQLModel, create_engine

from backend.app.api.routes.stores import _creative_context
from backend.app.models import ClientMessage, Store, Tenant, User, WeeklyPlan


def test_creative_context_uses_latest_plan_and_preserves_constraint_status() -> None:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        tenant = Tenant(name="Test tenant", slug="creative-context-test")
        session.add(tenant)
        session.flush()

        store = Store(
            tenant_id=tenant.id,
            name="Test store",
            slug="creative-context-store",
        )
        user = User(
            email="creative-context@example.com",
            hashed_password="not-a-real-password-hash",
        )
        session.add_all([store, user])
        session.flush()

        older_plan = WeeklyPlan(
            tenant_id=tenant.id,
            store_id=store.id,
            week_start="2026-12-14",
            decision={"discounts": [{"product_id": "old-product", "discount": 0.2}]},
            created_at=datetime.now(UTC) - timedelta(days=1),
        )
        latest_plan = WeeklyPlan(
            tenant_id=tenant.id,
            store_id=store.id,
            week_start="2026-12-21",
            decision={"discounts": [{"product_id": "new-product", "discount": 0.1}]},
            created_at=datetime.now(UTC),
        )
        approved = ClientMessage(
            tenant_id=tenant.id,
            store_id=store.id,
            user_id=user.id,
            message="لا تقدم خصمًا على المنتج الثاني",
            constraints={"no_discount_products": ["product-2"]},
            status="approved",
        )
        pending = ClientMessage(
            tenant_id=tenant.id,
            store_id=store.id,
            user_id=user.id,
            message="ارفع الخصم إلى 30%",
            constraints={"max_discount": 0.3},
            status="pending_approval",
        )
        session.add_all([older_plan, latest_plan, approved, pending])
        session.commit()

        context = _creative_context(session, store)

    assert context["selected_discounts"] == [
        {"product_id": "new-product", "discount": 0.1}
    ]
    assert context["plan_week_start"] == "2026-12-21"
    constraints_by_status = {
        item["status"]: item for item in context["customer_constraints"]
    }
    assert constraints_by_status["approved"] == {
        "message_id": str(approved.id),
        "status": "approved",
        "constraints": {"no_discount_products": ["product-2"]},
    }
    assert constraints_by_status["pending_approval"] == {
        "message_id": str(pending.id),
        "status": "pending_approval",
        "constraints": {"max_discount": 0.3},
    }
    assert set(constraints_by_status) == {"approved", "pending_approval"}


def test_creative_context_is_empty_when_no_confirmed_records_exist() -> None:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        tenant = Tenant(name="Empty tenant", slug="creative-context-empty")
        session.add(tenant)
        session.flush()
        store = Store(
            tenant_id=tenant.id,
            name="Empty store",
            slug="creative-context-empty-store",
        )
        session.add(store)
        session.commit()

        context = _creative_context(session, store)

    assert context == {
        "selected_discounts": [],
        "customer_constraints": [],
        "plan_week_start": None,
    }
