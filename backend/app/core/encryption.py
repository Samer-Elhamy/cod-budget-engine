from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet

from backend.app.core.config import settings


def _fernet() -> Fernet:
    raw = settings.CONNECTOR_CREDENTIALS_KEY.encode()
    digest = hashlib.sha256(raw).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_credentials(data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return _fernet().encrypt(payload).decode("ascii")


def decrypt_credentials(token: str) -> dict[str, Any]:
    payload = _fernet().decrypt(token.encode("ascii"))
    return json.loads(payload.decode("utf-8"))