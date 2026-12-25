from __future__ import annotations

import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("CONNECTOR_CREDENTIALS_KEY", "test-connector-key-32-chars-min!!!")
os.environ.setdefault("CELERY_TASK_ALWAYS_EAGER", "true")

from backend.app import crud  # noqa: E402
from backend.app.core.db import get_db  # noqa: E402
from backend.app.core.integrations import demo_store  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import (  # noqa: E402
    FeatureFlag,
    Store,
    StoreMembership,
    StoreStateCache,
    Tenant,
    UserCreate,
    UserRole,
)


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)

    def _override_db() -> Generator[Session, None, None]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = _override_db
    with Session(engine) as session:
        tenant = Tenant(name="متجر تجريبي", slug="demo")
        session.add(tenant)
        session.commit()
        session.refresh(tenant)
        store = Store(tenant_id=tenant.id, name="متجر تجريبي", slug="demo-store", weekly_budget=8000)
        session.add(store)
        session.add(FeatureFlag(key="ENGINE", value="a2"))
        session.add(FeatureFlag(key="TEAM", value="d0"))
        crud.create_user(
            session,
            UserCreate(
                email="admin@example.com",
                password="changethis-demo-admin",
                role=UserRole.admin,
                is_superuser=True,
            ),
        )
        owner = crud.create_user(
            session,
            UserCreate(
                email="owner@example.com",
                password="changethis-demo-owner",
                role=UserRole.store_owner,
            ),
        )
        session.add(
            StoreMembership(tenant_id=tenant.id, store_id=store.id, user_id=owner.id, role=UserRole.store_owner)
        )
        session.add(StoreStateCache(tenant_id=tenant.id, store_id=store.id, state=demo_store()))
        session.commit()

    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def auth_headers(client: TestClient) -> dict[str, str]:
    resp = client.post(
        "/api/v1/login/access-token",
        data={"username": "admin@example.com", "password": "changethis-demo-admin"},
    )
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}