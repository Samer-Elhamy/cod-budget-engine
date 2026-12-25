from __future__ import annotations

from fastapi.testclient import TestClient


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    token = client.post(
        "/api/v1/login/access-token",
        data={"username": email, "password": password},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_demo_flow_endpoints(client: TestClient) -> None:
    headers = _login(client, "admin@example.com", "changethis-demo-admin")
    store_id = client.get("/api/v1/stores", headers=headers).json()["data"][0]["id"]

    dash = client.get(f"/api/v1/stores/{store_id}/dashboard", headers=headers)
    assert dash.status_code == 200
    assert "sales_total" in dash.json()

    plan = client.post(f"/api/v1/stores/{store_id}/plan/generate", headers=headers)
    assert plan.status_code == 200
    assert plan.json()["plan"]["allocations"]

    recs = client.get(
        f"/api/v1/stores/{store_id}/recommendations",
        headers=headers,
        params={"status": "pending"},
    ).json()["data"]
    assert recs
    rid = recs[0]["id"]
    approve = client.post(f"/api/v1/recommendations/{rid}/approve", headers=headers, json={})
    assert approve.status_code == 200

    changelog = client.get(f"/api/v1/stores/{store_id}/changelog", headers=headers)
    assert changelog.status_code == 200
    assert changelog.json()["data"]

    ask = client.post(
        f"/api/v1/stores/{store_id}/ask",
        headers=headers,
        json={"question": "ليه الربح نزل؟", "kind": "diagnosis"},
    )
    assert ask.status_code == 200
    assert "diagnosis" in ask.json()

    status = client.get("/api/v1/system/status", headers=headers)
    assert status.status_code == 200
    assert "components" in status.json()

    exps = client.get("/api/v1/experiments", headers=headers)
    assert exps.status_code == 200
    assert "summary" in exps.json()

    report = client.get(
        f"/api/v1/stores/{store_id}/reports/monthly",
        headers=headers,
        params={"month": "2025-12", "format": "html"},
    )
    assert report.status_code == 200
    assert "text/html" in report.headers["content-type"]
    report_body = report.text
    assert "تقرير شهري" in report_body
    assert "إجمالي المبيعات" in report_body
    assert "جنيه" in report_body

    ads = client.get(f"/api/v1/stores/{store_id}/export/ads-manager.csv", headers=headers)
    assert ads.status_code == 200
    ads_lines = [ln for ln in ads.text.strip().splitlines() if ln]
    assert len(ads_lines) >= 2
    assert "UPDATE_BUDGET" in ads.text

    lead = client.post(
        "/api/v1/leads",
        json={"name": "أحمد", "phone": "01001234567", "store_url": "https://example.com", "track": "tool"},
    )
    assert lead.status_code == 200


def test_demo_login_credentials_match_env_example(client: TestClient) -> None:
    for email, password in (
        ("admin@example.com", "changethis-demo-admin"),
        ("owner@example.com", "changethis-demo-owner"),
    ):
        resp = client.post("/api/v1/login/access-token", data={"username": email, "password": password})
        assert resp.status_code == 200, email
        assert resp.json()["access_token"]