from __future__ import annotations

import uuid

from sqlmodel import Session, select

from backend.app import crud
from backend.app.core.config import settings
from backend.app.core.db import engine, init_db, tenant_context
from backend.app.core.integrations import demo_store
from backend.app.models import (
    FeatureFlag,
    Store,
    StoreMembership,
    StoreStateCache,
    Tenant,
    UserCreate,
    UserRole,
    WeeklyPlan,
)


def seed() -> None:
    init_db()
    with Session(engine) as session:
        tenant = session.exec(select(Tenant).where(Tenant.slug == "demo")).first()
        if not tenant:
            tenant = Tenant(name="متجر تجريبي", slug="demo")
            session.add(tenant)
            session.commit()
            session.refresh(tenant)

        store = session.exec(select(Store).where(Store.slug == "demo-store")).first()
        if not store:
            store = Store(
                tenant_id=tenant.id,
                name="متجر تجريبي",
                slug="demo-store",
                weekly_budget=8000.0,
            )
            session.add(store)
            session.commit()
            session.refresh(store)

        for key, val in (("ENGINE", "a2"), ("TEAM", "d0")):
            if not session.get(FeatureFlag, key):
                session.add(FeatureFlag(key=key, value=val))

        users_spec = [
            (settings.FIRST_SUPERUSER_EMAIL, settings.FIRST_SUPERUSER_PASSWORD, UserRole.admin, True),
            (settings.DEMO_STORE_OWNER_EMAIL, settings.DEMO_STORE_OWNER_PASSWORD, UserRole.store_owner, False),
            (settings.DEMO_MEDIA_BUYER_EMAIL, settings.DEMO_MEDIA_BUYER_PASSWORD, UserRole.media_buyer, False),
            (settings.DEMO_OPERATOR_EMAIL, settings.DEMO_OPERATOR_PASSWORD, UserRole.operator, False),
        ]
        for email, password, role, superuser in users_spec:
            if not crud.get_user_by_email(session, str(email)):
                crud.create_user(
                    session,
                    UserCreate(
                        email=email,
                        password=password,
                        full_name=role.value,
                        role=role,
                        is_superuser=superuser,
                    ),
                )

        tenant_context.set(str(tenant.id))
        for email, _, role, _ in users_spec:
            user = crud.get_user_by_email(session, str(email))
            if not user:
                continue
            exists = session.exec(
                select(StoreMembership).where(
                    StoreMembership.user_id == user.id,
                    StoreMembership.store_id == store.id,
                )
            ).first()
            if not exists:
                session.add(
                    StoreMembership(
                        tenant_id=tenant.id,
                        store_id=store.id,
                        user_id=user.id,
                        role=role if role != UserRole.admin else UserRole.media_buyer,
                    )
                )

        from backend.app.services.state_builder import _contract_state

        state = _contract_state(demo_store(seed=42, weeks=12))
        state["store_id"] = str(store.id)
        cache = session.get(StoreStateCache, store.id)
        if not cache:
            cache = StoreStateCache(tenant_id=tenant.id, store_id=store.id, state=state)
            session.add(cache)
        else:
            cache.state = state
        session.commit()

        from backend.app.services.plans import generate_plan

        if not session.exec(select(WeeklyPlan).where(WeeklyPlan.store_id == store.id)).first():
            generate_plan(session, store, week=None, user_id=None)

        session.commit()
        print("Seed complete: tenant demo, store demo-store, demo users.")


if __name__ == "__main__":
    seed()