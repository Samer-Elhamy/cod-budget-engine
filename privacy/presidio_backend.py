"""Optional Presidio backend with custom Egyptian recognizers."""

from __future__ import annotations

import os
from typing import Any

_PRESIDIO_OK = False
_analyzer = None
_anonymizer = None


def _try_presidio():
    global _PRESIDIO_OK, _analyzer, _anonymizer
    if _analyzer is not None:
        return _PRESIDIO_OK
    try:
        import os

        os.environ.setdefault("PRESIDIO_ANALYZER_IGNORE_WARNINGS", "1")
        from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
        from presidio_anonymizer import AnonymizerEngine

        analyzer = AnalyzerEngine()
        mobile_pat = Pattern(name="eg_mobile", regex=r"(?:\+20|0020|0)?1[0125]\d{8}", score=0.85)
        id_pat = Pattern(name="eg_nid", regex=r"\b\d{14}\b", score=0.9)
        analyzer.registry.add_recognizer(
            PatternRecognizer(supported_entity="PHONE_NUMBER", patterns=[mobile_pat])
        )
        analyzer.registry.add_recognizer(
            PatternRecognizer(supported_entity="EGYPT_NATIONAL_ID", patterns=[id_pat])
        )
        _analyzer = analyzer
        _anonymizer = AnonymizerEngine()
        _PRESIDIO_OK = True
    except Exception:
        _PRESIDIO_OK = False
    return _PRESIDIO_OK


def scrub_text_presidio(text: str) -> str | None:
    if not _try_presidio():
        return None
    assert _analyzer is not None and _anonymizer is not None
    results = _analyzer.analyze(text=text, language="en")
    return _anonymizer.anonymize(text=text, analyzer_results=results).text


def available() -> bool:
    return False if os.environ.get("PRIVACY_SKIP_PRESIDIO", "1") == "1" else _try_presidio()