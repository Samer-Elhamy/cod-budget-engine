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