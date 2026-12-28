from __future__ import annotations

from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    assert client.get("/api/v1/health").json()["status"] == "ok"


def test_login_and_stores(client: TestClient, auth_headers: dict[str, str]) -> None:
    stores = client.get("/api/v1/stores", headers=auth_headers).json()
    assert isinstance(stores, list)
    assert len(stores) >= 1
    assert {"id", "name", "currency"} <= set(stores[0])


def test_generate_plan(client: TestClient, auth_headers: dict[str, str]) -> None:
    stores = client.get("/api/v1/stores", headers=auth_headers).json()
    store_id = stores[0]["id"]
    response = client.post(f"/api/v1/stores/{store_id}/plan/generate", headers=auth_headers)
    assert response.status_code == 200, response.text
    decision = response.json()
    assert decision["engine"] in ("a", "a2", "milp")
    assert decision["validator"]["passed"] is True
    assert decision["plan_id"]

    persisted = client.get(f"/api/v1/stores/{store_id}/plan", headers=auth_headers)
    assert persisted.status_code == 200
    assert persisted.json()["plan_id"] == decision["plan_id"]
