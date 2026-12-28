from __future__ import annotations

import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-unit-tests-32-bytes-minimum")
os.environ.setdefault("CONNECTOR_CREDENTIALS_KEY", "test-connector-key-32-chars-min!!!")
os.environ.setdefault("CELERY_TASK_ALWAYS_EAGER", "true")
os.environ.setdefault("ALLOW_DEMO_DATA", "true")

from backend.app import crud  # noqa: E402
from backend.app.core.db import get_db  # noqa: E402
from backend.app.core.integrations import demo_store  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import (  # noqa: E402
    FeatureFlag, Store, StoreMembership, StoreStateCache, Tenant, UserCreate, UserRole,
)


def _deterministic_demo_state() -> dict:
    """Keep the fixture's prior weekly spend aligned with its weekly budget."""
    state = demo_store(seed=42, weeks=12)
    products = state.get("products") or []
    ad_sets = state.get("ad_sets") or []
    if not products or not ad_sets:
        return state

    share = 8000.0 / len(ad_sets)
    history = []
    for index, ad_set in enumerate(ad_sets):
        ad_set["status"] = "active"
        ad_set["spend_last_week"] = share
        product_ids = ad_set.get("product_ids") or [products[index % len(products)]["id"]]
        product_id = str(product_ids[0])
        product = next((item for item in products if str(item["id"]) == product_id), products[index % len(products)])
        sizes = product.get("sizes") or {}
        size_sales = {str(size): 1 for size in sizes}
        history.append({
            "week_start": "2026-12-14",
            "product_id": product_id,
            "ad_set_id": str(ad_set["id"]),
            "spend": share,
            "impressions": 1000,
            "clicks": 100,
            "orders": 10,
            "delivered": 8,
            "refused": 2,
            "returned": 0,
            "revenue": share,
            "size_sales": size_sales,
        })
    state["budget_weekly"] = 8000.0
    state["history"] = history
    # Keep the synthetic API fixture solvent after simulator operating cash
    # outflows. Production cash always comes from the store's imported snapshot.
    state["cash_available"] = max(
        float(state.get("cash_available", 0.0)),
        2.0 * state["budget_weekly"],
    )
    return state


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(test_engine)

    def override_db() -> Generator[Session, None, None]:
        with Session(test_engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    with Session(test_engine) as session:
        tenant = Tenant(name="متجر تجريبي", slug="demo")
        session.add(tenant)
        session.commit()
        session.refresh(tenant)
        store = Store(
            tenant_id=tenant.id, name="متجر تجريبي",
            slug="demo-store", weekly_budget=8000, currency="EGP",
        )
        session.add(store)
        session.add(FeatureFlag(key="ENGINE", value="a2"))
        session.add(FeatureFlag(key="TEAM", value="d0"))
        crud.create_user(
            session,
            UserCreate(
                email="admin@example.com", password="changethis-demo-admin",
                role=UserRole.admin, is_superuser=True,
            ),
        )
        owner = crud.create_user(
            session,
            UserCreate(
                email="owner@example.com", password="changethis-demo-owner",
                role=UserRole.store_owner,
            ),
        )
        operator = crud.create_user(
            session,
            UserCreate(
                email="operator@example.com", password="changethis-demo-operator",
                role=UserRole.operator,
            ),
        )
        buyer = crud.create_user(
            session,
            UserCreate(
                email="buyer@example.com", password="changethis-demo-buyer",
                role=UserRole.media_buyer,
            ),
        )
        session.add_all([
            StoreMembership(tenant_id=tenant.id, store_id=store.id, user_id=owner.id, role=UserRole.store_owner),
            StoreMembership(tenant_id=tenant.id, store_id=store.id, user_id=operator.id, role=UserRole.operator),
            StoreMembership(tenant_id=tenant.id, store_id=store.id, user_id=buyer.id, role=UserRole.media_buyer),
            StoreStateCache(
                tenant_id=tenant.id,
                store_id=store.id,
                state=_deterministic_demo_state(),
            ),
        ])
        session.commit()

    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def auth_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/login/access-token",
        data={"username": "admin@example.com", "password": "changethis-demo-admin"},
    )
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def owner_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/login/access-token",
        data={"username": "owner@example.com", "password": "changethis-demo-owner"},
    )
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def operator_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/login/access-token",
        data={"username": "operator@example.com", "password": "changethis-demo-operator"},
    )
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def buyer_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/login/access-token",
        data={"username": "buyer@example.com", "password": "changethis-demo-buyer"},
    )
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
