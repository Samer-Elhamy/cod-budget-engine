from __future__ import annotations

from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine
from sqlmodel.pool import StaticPool

from backend.app import crud
from backend.app.core.db import get_db
from backend.app.main import app
from backend.app.models import Store, StoreMembership, Tenant, UserCreate, UserRole


def test_user_cannot_access_other_store() -> None:
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    from sqlmodel import SQLModel
    SQLModel.metadata.create_all(test_engine)

    def override_db():
        with Session(test_engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    with Session(test_engine) as session:
        tenant_a = Tenant(name="tenant-a", slug="tenant-a")
        tenant_b = Tenant(name="tenant-b", slug="tenant-b")
        session.add_all([tenant_a, tenant_b])
        session.commit()
        session.refresh(tenant_a)
        session.refresh(tenant_b)
        store_a = Store(tenant_id=tenant_a.id, name="store-a", slug="store-a")
        store_b = Store(tenant_id=tenant_b.id, name="store-b", slug="store-b")
        session.add_all([store_a, store_b])
        session.commit()
        session.refresh(store_a)
        session.refresh(store_b)
        user = crud.create_user(
            session,
            UserCreate(email="tenant-a@example.com", password="password1234", role=UserRole.store_owner),
        )
        session.add(StoreMembership(
            tenant_id=tenant_a.id, store_id=store_a.id,
            user_id=user.id, role=UserRole.store_owner,
        ))
        session.commit()
        store_a_id, store_b_id = str(store_a.id), str(store_b.id)

    with TestClient(app) as test_client:
        token = test_client.post(
            "/api/v1/login/access-token",
            data={"username": "tenant-a@example.com", "password": "password1234"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert test_client.get(f"/api/v1/stores/{store_a_id}/dashboard", headers=headers).status_code == 200
        assert test_client.get(f"/api/v1/stores/{store_b_id}/dashboard", headers=headers).status_code == 404
    app.dependency_overrides.clear()
