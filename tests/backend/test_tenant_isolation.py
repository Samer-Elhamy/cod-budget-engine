from __future__ import annotations

from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine
from sqlmodel.pool import StaticPool

from backend.app import crud
from backend.app.core.db import get_db
from backend.app.main import app
from backend.app.models import Store, StoreMembership, Tenant, UserCreate, UserRole


def test_user_cannot_access_other_store() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    from sqlmodel import SQLModel

    SQLModel.metadata.create_all(engine)

    def _db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = _db
    with Session(engine) as session:
        t1 = Tenant(name="t1", slug="t1")
        t2 = Tenant(name="t2", slug="t2")
        session.add(t1)
        session.add(t2)
        session.commit()
        session.refresh(t1)
        session.refresh(t2)
        s1 = Store(tenant_id=t1.id, name="s1", slug="s1")
        s2 = Store(tenant_id=t2.id, name="s2", slug="s2")
        session.add(s1)
        session.add(s2)
        session.commit()
        session.refresh(s1)
        session.refresh(s2)
        user = crud.create_user(
            session,
            UserCreate(email="u1@example.com", password="password1234", role=UserRole.store_owner),
        )
        session.add(
            StoreMembership(tenant_id=t1.id, store_id=s1.id, user_id=user.id, role=UserRole.store_owner)
        )
        session.commit()
        s1_id = str(s1.id)
        s2_id = str(s2.id)

    client = TestClient(app)
    token = client.post(
        "/api/v1/login/access-token",
        data={"username": "u1@example.com", "password": "password1234"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    ok = client.get(f"/api/v1/stores/{s1_id}/dashboard", headers=headers)
    assert ok.status_code == 200
    forbidden = client.get(f"/api/v1/stores/{s2_id}/dashboard", headers=headers)
    assert forbidden.status_code == 403
    app.dependency_overrides.clear()