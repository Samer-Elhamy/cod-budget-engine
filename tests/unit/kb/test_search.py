"""Knowledge-base lexical search on demo seed."""

from __future__ import annotations

import kb
from kb.search import build_index
from kb.loader import load_default_documents


def test_load_demo_documents_non_empty():
    docs = load_default_documents()
    kinds = {d.kind for d in docs}
    assert len(docs) > 50
    assert "weekly_product_outcome" in kinds
    assert "known_cause" in kinds
    assert "refusal_case" in kinds


def test_search_courier_refusal_finds_known_cause():
    kb.reload_index()
    hits = kb.search("تأخير الشحن رفض", k=5)
    assert hits
    joined = " ".join(h.document.doc_id + h.document.text for h in hits)
    assert "courier_delay_refusal" in joined


def test_search_stockout_finds_inventory_cause():
    kb.reload_index()
    hits = kb.search("نقص مقاسات مخزون stockout", k=5)
    assert hits
    ids = {h.document.doc_id for h in hits}
    texts = " ".join(h.document.text for h in hits)
    assert "size_stockout_pressure" in ids or "size_stockout_pressure" in texts
    assert any(h.document.kind in ("stockout_case", "known_cause") for h in hits)


def test_search_allocation_reason_inventory_guard():
    from kb.search import search as index_search

    index = build_index()
    hits = index_search(index, "inventory_guard مخزون مقاسات", k=5)
    assert hits
    assert any(
        "inventory_guard" in h.document.text or h.document.metadata.get("reason_code") == "inventory_guard"
        for h in hits
    )


def test_search_returns_scores_descending():
    kb.reload_index()
    hits = kb.search("تيشيرت p1 g1", k=5)
    assert len(hits) >= 1
    scores = [h.score for h in hits]
    assert scores == sorted(scores, reverse=True)