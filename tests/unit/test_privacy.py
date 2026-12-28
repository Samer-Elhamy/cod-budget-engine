from __future__ import annotations

import os

from privacy import scrub_record, scrub_text


def test_scrub_egypt_mobile():
    t = scrub_text("اتصل على 01012345678 أو +2010123456789")
    assert "01012345678" not in t
    assert "<PHONE>" in t


def test_scrub_arabic_indic_mobile():
    t = scrub_text("٠١٠١٢٣٤٥٦٧٨")
    assert "<PHONE>" in t or "٠" not in t


def test_scrub_national_id():
    t = scrub_text("الرقم القومي 29012345678901")
    assert "29012345678901" not in t


def test_scrub_email():
    t = scrub_text("البريد user@example.com")
    assert "user@example.com" not in t


def test_scrub_record_hashes_customer(monkeypatch):
    monkeypatch.setenv("PII_SALT", "unit-test-salt-that-is-long-enough-32")
    out = scrub_record(
        {"customer_id": "abc-42", "note": "محمد أحمد"},
        fields=["customer_id", "note"],
    )
    assert out["customer_id"].startswith("cust_")
    assert out["customer_id"] != "abc-42"


def test_scrub_recurses_through_nested_lists_and_sensitive_fields(monkeypatch):
    monkeypatch.setenv("PII_SALT", "unit-test-salt-that-is-long-enough-32")
    record = {
        "orders": [
            {
                "customer": {
                    "id": "customer-42",
                    "name": "John Doe",
                    "email": "mona@example.com",
                    "phone": "01012345678",
                    "address": "Cairo",
                }
            },
            ["اتصل على 01012345678", {"user_id": "u-123"}],
        ],
        "safe_note": "internal note",
    }
    output = scrub_record(record)
    serialized = str(output)
    for private_value in (
        "customer-42", "John Doe", "mona@example.com",
        "01012345678", "Cairo", "u-123",
    ):
        assert private_value not in serialized
    assert output["safe_note"] == "internal note"


def test_scrub_only_changes_requested_top_level_fields(monkeypatch):
    monkeypatch.setenv("PII_SALT", "unit-test-salt-that-is-long-enough-32")
    output = scrub_record(
        {"customer_id": "raw-1", "note": "user@example.com"},
        fields=["customer_id"],
    )
    assert output["customer_id"].startswith("cust_")
    assert output["note"] == "user@example.com"
