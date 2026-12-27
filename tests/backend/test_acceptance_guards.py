from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.services import plans as plan_service
from core.engine import plan_week as real_plan_week


def test_demo_state_is_not_used_when_demo_mode_is_disabled(
    client: TestClient,
    owner_headers: dict[str, str],
    monkeypatch,
) -> None:
    from backend.app.services import state_builder

    monkeypatch.setattr(state_builder.settings, "ALLOW_DEMO_DATA", False)
    store_id = client.get("/api/v1/stores", headers=owner_headers).json()["data"][0]["id"]
    response = client.post(
        f"/api/v1/stores/{store_id}/plan/generate",
        headers=owner_headers,
    )
    assert response.status_code == 409
    assert "لا توجد بيانات متجر فعلية" in response.text


def test_plan_validator_failure_prevents_persistence(
    client: TestClient,
    owner_headers: dict[str, str],
    monkeypatch,
) -> None:
    def invalid_plan(state, constraints=None, engine=None):
        decision = real_plan_week(state, constraints=constraints, engine=engine)
        decision["validator"] = {
            "passed": False,
            "violations": [{"code": "TEST_BLOCK", "message_ar": "رفض اختبار"}],
        }
        return decision

    monkeypatch.setattr(plan_service, "plan_week", invalid_plan)
    store_id = client.get("/api/v1/stores", headers=owner_headers).json()["data"][0]["id"]
    response = client.post(
        f"/api/v1/stores/{store_id}/plan/generate",
        headers=owner_headers,
    )
    assert response.status_code == 422
    assert "TEST_BLOCK" in response.text

    persisted = client.get(f"/api/v1/stores/{store_id}/plan", headers=owner_headers)
    assert persisted.status_code == 200
    assert persisted.json()["plan"] is None
    pending = client.get(
        f"/api/v1/stores/{store_id}/recommendations?status=pending",
        headers=owner_headers,
    )
    assert pending.status_code == 200
    assert pending.json()["count"] == 0
