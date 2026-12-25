"""Pytest configuration for cod-budget-engine."""

from __future__ import annotations

import os
import os
import sys
from pathlib import Path

os.environ.setdefault("COD_ENGINE_ESTIMATE_FAST", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("GATEWAY_FAKE_ONLY", "1")
os.environ.setdefault("PII_SALT", "test-salt")
os.environ.setdefault("PRIVACY_SKIP_PRESIDIO", "1")


def pytest_runtest_setup(item):
    from gateway.client import reset_gateway

    reset_gateway()