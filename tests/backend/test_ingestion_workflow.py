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
    store_id = client.get("/api/v1/stores", headers=owner_headers).json()[0]["id"]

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

    dashboard = client.get(
        f"/api/v1/stores/{store_id}/dashboard",
        headers=owner_headers,
    )
    assert dashboard.status_code == 200, dashboard.text
    weekly = dashboard.json()["weekly"]
    assert weekly, "dashboard must derive weekly trends from canonical snapshots"
    assert weekly[0]["sales"] == 500.0
    assert weekly[0]["ad_spend"] == 8000.0

    generated = client.post(
        f"/api/v1/stores/{store_id}/plan/generate?week=2026-12-21",
        headers=owner_headers,
    )
    assert generated.status_code == 200, generated.text
    decision = generated.json()
    assert decision["engine"] == "a2"
    assert decision["validator"]["passed"] is True
    assert all("reason_en" in row for row in decision["allocations"])
    assert all("reason_en" in row for row in decision["discounts"])

    listed = client.get(
        f"/api/v1/stores/{store_id}/recommendations?status=pending",
        headers=owner_headers,
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["title_en"]
    assert listed.json()[0]["detail_en"]
    recommendation_id = listed.json()[0]["id"]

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
    assert any(row["action"] == "recommendation.approve" for row in changelog.json())
    approved_event = next(row for row in changelog.json() if row["action"] == "recommendation.approve")
    assert approved_event["action_en"]
    assert approved_event["payload_summary_en"]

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

    report_en = client.get(
        f"/api/v1/stores/{store_id}/reports/monthly?month=2026-12&format=html&language=en",
        headers=owner_headers,
    )
    assert report_en.status_code == 200, report_en.text
    assert '<html lang="en" dir="ltr">' in report_en.text
    assert "Gross order value" in report_en.text
    assert "490.00 EGP" in report_en.text
    assert "Not available — no recorded events exist for this metric." in report_en.text


def test_rejection_is_audited_and_cannot_be_repeated(
    client: TestClient,
    owner_headers: dict[str, str],
) -> None:
    store_id = client.get("/api/v1/stores", headers=owner_headers).json()[0]["id"]
    plan = client.post(f"/api/v1/stores/{store_id}/plan/generate", headers=owner_headers)
    assert plan.status_code == 200, plan.text
    pending = client.get(
        f"/api/v1/stores/{store_id}/recommendations?status=pending",
        headers=owner_headers,
    ).json()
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
    history = client.get(f"/api/v1/stores/{store_id}/changelog", headers=owner_headers).json()
    assert any(item["action"] == "recommendation.reject" for item in history)


def test_role_permissions_are_enforced(
    client: TestClient,
    owner_headers: dict[str, str],
    buyer_headers: dict[str, str],
    operator_headers: dict[str, str],
) -> None:
    store_id = client.get("/api/v1/stores", headers=owner_headers).json()[0]["id"]
    plan = client.post(f"/api/v1/stores/{store_id}/plan/generate", headers=owner_headers)
    assert plan.status_code == 200, plan.text
    recommendation_id = client.get(
        f"/api/v1/stores/{store_id}/recommendations?status=pending",
        headers=owner_headers,
    ).json()[0]["id"]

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


def test_api_shapes_match_frontend_contracts(
    client: TestClient,
    owner_headers: dict[str, str],
) -> None:
    store_id = client.get("/api/v1/stores", headers=owner_headers).json()[0]["id"]
    dashboard = client.get(f"/api/v1/stores/{store_id}/dashboard", headers=owner_headers)
    assert dashboard.status_code == 200
    payload = dashboard.json()
    assert {"sales", "refusal_rate", "inventory_by_size", "cash", "weekly"} <= set(payload)

    message = client.post(
        f"/api/v1/stores/{store_id}/messages",
        headers=owner_headers,
        json={"text": "راجع حالة الشحنات"},
    )
    assert message.status_code in {200, 409, 422, 503}

    system = client.get("/api/v1/system/status", headers=owner_headers)
    assert system.status_code == 200
    assert isinstance(system.json(), list)
    if system.json():
        assert {"component", "status", "flag", "version"} <= set(system.json()[0])


def test_upload_validation_errors_include_english_messages(
    client: TestClient,
    owner_headers: dict[str, str],
) -> None:
    store_id = client.get("/api/v1/stores", headers=owner_headers).json()[0]["id"]
    response = client.post(
        f"/api/v1/stores/{store_id}/uploads/orders",
        headers=owner_headers,
        files={
            "file": (
                "orders.csv",
                (
                    "order_id,order_date,product_id,size,quantity,total\\n"
                    "O-1,not-a-date,P-1,M,1,-5\\n"
                ).encode("utf-8"),
                "text/csv",
            )
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["ok"] is False
    assert any(
        error["message_en"] == "The order date is missing or invalid."
        for error in payload["errors"]
    )
