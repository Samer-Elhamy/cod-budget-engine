from __future__ import annotations

from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    assert client.get("/api/v1/health").json()["status"] == "ok"


def test_login_and_stores(client: TestClient, auth_headers: dict[str, str]) -> None:
    stores = client.get("/api/v1/stores", headers=auth_headers).json()
    assert stores["count"] >= 1


def test_generate_plan(client: TestClient, auth_headers: dict[str, str]) -> None:
    stores = client.get("/api/v1/stores", headers=auth_headers).json()["data"]
    store_id = stores[0]["id"]
    resp = client.post(f"/api/v1/stores/{store_id}/plan/generate", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["plan"]["engine"] in ("a", "a2", "milp")