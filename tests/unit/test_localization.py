from backend.app.services.localization import (
    localize_changelog,
    localize_plan,
    localize_recommendation_payload,
    localize_http_error,
    upload_error_english,
)


def test_plan_localization_adds_english_fields_without_mutating_saved_decision():
    decision = {
        "allocations": [
            {
                "ad_set_id": "ad-1",
                "budget": 1000,
                "reason_code": "milp_optimal",
                "reason_ar": "حل MILP",
            }
        ],
        "discounts": [{"product_id": "p-1", "discount": 0.2, "reason_ar": "خصم"}],
        "validator": {
            "passed": False,
            "violations": [{"code": "CASH_SPEND_CAP", "message_ar": "تجاوز الكاش"}],
        },
    }

    localized = localize_plan(decision)

    assert localized["allocations"][0]["reason_en"].startswith("MILP allocation")
    assert localized["discounts"][0]["reason_en"].startswith("A 20% discount")
    assert localized["validator"]["violations"][0]["message_en"].startswith("Total spend")
    assert "reason_en" not in decision["allocations"][0]
    assert "message_en" not in decision["validator"]["violations"][0]


def test_recommendation_and_changelog_have_english_descriptions():
    recommendation = localize_recommendation_payload(
        ad_set_id="ad-1",
        payload={"ad_set_name": "Summer dresses", "reason_code": "scale_winner"},
    )
    assert recommendation["title_en"] == "Budget adjustment for Summer dresses"
    assert "strong ROAS" in recommendation["detail_en"]

    action, summary = localize_changelog(
        "recommendation.approve",
        {"ad_set_id": "ad-1"},
    )
    assert action == "Budget recommendation approved"
    assert summary.endswith("ad-1")


def test_upload_error_has_english_message_and_location():
    error = upload_error_english({
        "row": 4,
        "column": "order_id",
        "message_ar": "رقم الطلب مطلوب.",
    })
    assert error["message_en"] == "Order ID is required."
    assert error["location_en"] == "Row 4"



def test_http_error_has_safe_english_translation():
    assert localize_http_error("بيانات الدخول غير صحيحة") == "The email or password is incorrect."
    assert "missing or invalid" in localize_http_error("حقل مطلوب")
    assert localize_http_error({"message": "internal"}) == (
        "The request contains invalid or incomplete data. Review the submitted fields."
    )
