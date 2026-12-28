from __future__ import annotations

from fastapi.testclient import TestClient


def _upload(
    client: TestClient,
    headers: dict[str, str],
    store_id: str,
    kind: str,
    filename: str,
    csv_text: str,
):
    response = client.post(
        f"/api/v1/stores/{store_id}/uploads/{kind}",
        headers=headers,
        files={"file": (filename, csv_text.encode("utf-8"), "text/csv")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True, response.text
    return response.json()


def test_real_ingestion_to_plan_approval_report_and_export(
    client: TestClient,
    owner_headers: dict[str, str],
) -> None:
    store_id = client.get("/api/v1/stores", headers=owner_headers).json()["data"][0]["id"]

    _upload(
        client, owner_headers, store_id, "products", "products.csv",
        "product_id,product_name,category,price,unit_cost,ship_cost,refusal_cost,cod_fee_rate,core_sizes,stale_value\n"
        "P-100,T-Shirt,apparel,500,200,40,50,0.03,M,30\n",
    )
    _upload(
        client, owner_headers, store_id, "inventory", "inventory.csv",
        "product_id,size,quantity\nP-100,M,6\nP-100,L,4\n",
    )
    _upload(
        client, owner_headers, store_id, "orders", "orders.csv",
        "order_id,order_date,product_id,size,quantity,total,ad_set_id,cash_collected\n"
        "O-100,2026-12-18,P-100,M,1,500,AD-100,490\n",
    )
    _upload(
        client, owner_headers, store_id, "ad_spend", "ad-spend.csv",
        "ad_set_id,campaign_id,date,spend,impressions,clicks\n"
        "AD-100,C-100,2026-12-20,8000,10000,200\n",
    )
    _upload(
        client, owner_headers, store_id, "shipments", "shipments.csv",
        "shipment_id,order_id,status,delivered_at\nS-100,O-100,delivered,2026-12-22\n",
    )

    cash = client.put(
        f"/api/v1/stores/{store_id}/cash",
        headers=owner_headers,
        json={"cash_available": 12000},
    )
    assert cash.status_code == 200, cash.text

    generated = client.post(
        f"/api/v1/stores/{store_id}/plan/generate?week=2026-12-21",
        headers=owner_headers,
    )
    assert generated.status_code == 200, generated.text
    decision = generated.json()["plan"]
    assert decision["engine"] == "a2"
    assert decision["validator"]["passed"] is True

    listed = client.get(
        f"/api/v1/stores/{store_id}/recommendations?status=pending",
        headers=owner_headers,
    )
    assert listed.status_code == 200
    assert len(listed.json()["data"]) == 1
    recommendation_id = listed.json()["data"][0]["id"]

    approved = client.post(
        f"/api/v1/recommendations/{recommendation_id}/approve",
        headers=owner_headers,
        json={"note": "موافقة الميديا باير"},
    )
    assert approved.status_code == 200, approved.text
    duplicate = client.post(
        f"/api/v1/recommendations/{recommendation_id}/approve",
        headers=owner_headers,
        json={"note": "محاولة موافقة ثانية"},
    )
    assert duplicate.status_code == 409

    changelog = client.get(f"/api/v1/stores/{store_id}/changelog", headers=owner_headers)
    assert changelog.status_code == 200
    assert any(row["action"] == "recommendation.approve" for row in changelog.json()["data"])

    exported = client.get(
        f"/api/v1/stores/{store_id}/export/ads-manager.csv",
        headers=owner_headers,
    )
    assert exported.status_code == 200
    assert "AD-100" in exported.text
    assert "Daily Budget" in exported.text
    assert "Campaign ID" in exported.text

    report = client.get(
        f"/api/v1/stores/{store_id}/reports/monthly?month=2026-12&format=html",
        headers=owner_headers,
    )
    assert report.status_code == 200
    assert "490.00 جنيه" in report.text
    assert "غير متاح — لا توجد أحداث موثقة" in report.text


def test_rejection_is_audited_and_cannot_be_repeated(
    client: TestClient,
    owner_headers: dict[str, str],
) -> None:
    store_id = client.get("/api/v1/stores", headers=owner_headers).json()["data"][0]["id"]
    plan = client.post(f"/api/v1/stores/{store_id}/plan/generate", headers=owner_headers)
    assert plan.status_code == 200, plan.text
    pending = client.get(
        f"/api/v1/stores/{store_id}/recommendations?status=pending",
        headers=owner_headers,
    ).json()["data"]
    recommendation_id = pending[0]["id"]

    missing_note = client.post(
        f"/api/v1/recommendations/{recommendation_id}/reject",
        headers=owner_headers,
        json={"note": ""},
    )
    assert missing_note.status_code == 400

    rejected = client.post(
        f"/api/v1/recommendations/{recommendation_id}/reject",
        headers=owner_headers,
        json={"note": "الرفض بسبب المخزون"},
    )
    assert rejected.status_code == 200, rejected.text
    repeated = client.post(
        f"/api/v1/recommendations/{recommendation_id}/reject",
        headers=owner_headers,
        json={"note": "محاولة ثانية"},
    )
    assert repeated.status_code == 409
    history = client.get(f"/api/v1/stores/{store_id}/changelog", headers=owner_headers).json()["data"]
    assert any(item["action"] == "recommendation.reject" for item in history)


def test_role_permissions_are_enforced(
    client: TestClient,
    owner_headers: dict[str, str],
    buyer_headers: dict[str, str],
    operator_headers: dict[str, str],
) -> None:
    store_id = client.get("/api/v1/stores", headers=owner_headers).json()["data"][0]["id"]
    plan = client.post(f"/api/v1/stores/{store_id}/plan/generate", headers=owner_headers)
    assert plan.status_code == 200, plan.text
    recommendation_id = client.get(
        f"/api/v1/stores/{store_id}/recommendations?status=pending",
        headers=owner_headers,
    ).json()["data"][0]["id"]

    buyer_upload = client.post(
        f"/api/v1/stores/{store_id}/uploads/inventory",
        headers=buyer_headers,
        files={"file": ("inventory.csv", b"product_id,size,quantity\nP,M,2\n", "text/csv")},
    )
    assert buyer_upload.status_code == 403

    operator_approval = client.post(
        f"/api/v1/recommendations/{recommendation_id}/approve",
        headers=operator_headers,
        json={"note": "محاولة مشغل"},
    )
    assert operator_approval.status_code == 403

    operator_upload = client.post(
        f"/api/v1/stores/{store_id}/uploads/inventory",
        headers=operator_headers,
        files={"file": ("inventory.csv", b"product_id,size,quantity\nP,M,2\n", "text/csv")},
    )
    assert operator_upload.status_code == 200, operator_upload.text


def test_history_uses_delivered_net_revenue_and_unit_counts():
    from backend.app.services.state_builder import _history_from_payload

    payload = {
        "ad_spend": [],
        "orders": [
            {"id": "O-1", "order_date": "2026-12-21", "ad_set_id": "AD-1", "total": 750},
            {"id": "O-2", "order_date": "2026-12-22", "ad_set_id": "AD-1", "total": 400},
            {"id": "O-3", "order_date": "2026-12-23", "ad_set_id": "AD-1", "total": 300},
        ],
        "order_items": [
            {"order_id": "O-1", "product_id": "P-1", "size": "M", "quantity": 2, "line_total": 500},
            {"order_id": "O-1", "product_id": "P-2", "size": "L", "quantity": 1, "line_total": 250},
            {"order_id": "O-2", "product_id": "P-1", "size": "M", "quantity": 1, "line_total": 400},
            {"order_id": "O-3", "product_id": "P-1", "size": "M", "quantity": 1, "line_total": 300},
        ],
        "shipments": [
            {"order_id": "O-1", "status": "delivered"},
            {"order_id": "O-2", "status": "refused"},
            {"order_id": "O-3", "status": "delivered"},
            {"order_id": "O-3", "status": "returned"},
        ],
    }
    history = _history_from_payload(payload, {"AD-1": {"P-1": 0.5, "P-2": 0.5}})
    by_product = {row["product_id"]: row for row in history}

    assert by_product["P-1"]["orders"] == 4
    assert by_product["P-1"]["delivered"] == 3
    assert by_product["P-1"]["refused"] == 1
    assert by_product["P-1"]["returned"] == 1
    assert by_product["P-1"]["revenue"] == 500.0
    assert by_product["P-1"]["returned_revenue"] == 300.0
    assert by_product["P-1"]["returned_revenue"] == 300.0
    assert by_product["P-2"]["orders"] == 1
    assert by_product["P-2"]["delivered"] == 1
    assert by_product["P-2"]["revenue"] == 250.0


def test_ask_creative_kind_uses_creative_path_and_keeps_response_contract(
    client: TestClient,
    owner_headers: dict[str, str],
    monkeypatch,
) -> None:
    from backend.app.api.routes import stores as store_routes

    captured = {}
    def fake_creative(brief, state, tenant_id=None):
        captured["brief"] = brief
        captured["tenant_id"] = tenant_id
        return {
            "angles": ["زاوية المنتج اليومي"],
            "offers": ["شحن مجاني"],
            "trace": [],
            "cost": 0.0,
        }

    monkeypatch.setattr(store_routes, "creative", fake_creative)
    store_id = client.get("/api/v1/stores", headers=owner_headers).json()["data"][0]["id"]
    response = client.post(
        f"/api/v1/stores/{store_id}/ask",
        headers=owner_headers,
        json={"question": "اقترح أفكارًا للحملة", "kind": "creative"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["kind"] == "creative"
    assert payload["diagnosis"]["mode"] == "creative"
    assert "زاوية المنتج اليومي" in payload["diagnosis"]["recommendation_ar"]
    assert captured["tenant_id"]
