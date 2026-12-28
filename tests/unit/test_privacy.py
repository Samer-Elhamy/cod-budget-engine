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


def test_scrub_record_hashes_customer():
    os.environ["PII_SALT"] = "unit-test"
    out = scrub_record({"customer_id": "abc-42", "note": "محمد أحمد"}, fields=["customer_id", "note"])
    assert out["customer_id"].startswith("cust_")
    assert out["customer_id"] != "abc-42"

def test_scrub_record_recurses_into_arrays_and_nested_objects():
    out = scrub_record(
        {
            "events": [
                {"message": "اتصل 01012345678"},
                {"message": "mail: nested@example.com"},
            ]
        },
        fields=["events"],
    )
    serialized = str(out)
    assert "01012345678" not in serialized
    assert "nested@example.com" not in serialized


def test_production_requires_a_private_pii_hash_salt(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("PII_SALT", raising=False)
    import pytest
    with pytest.raises(RuntimeError, match="PII_SALT"):
        scrub_record({"customer_id": "customer-1"})


def test_production_settings_require_real_secrets_and_pii_salt():
    import pytest
    from pydantic import ValidationError
    from backend.app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY="s" * 40,
            CONNECTOR_CREDENTIALS_KEY="c" * 40,
            PII_SALT="too-short",
            ALLOW_DEMO_DATA=False,
        )

    settings = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        SECRET_KEY="s" * 40,
        CONNECTOR_CREDENTIALS_KEY="c" * 40,
        PII_SALT="p" * 40,
        ALLOW_DEMO_DATA=False,
    )
    assert settings.PII_SALT == "p" * 40
