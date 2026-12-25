from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter

from backend.app.api.deps import CurrentUser
from backend.app.core.integrations import system_components
from backend.app.services.flags import list_flags
from backend.app.api.deps import SessionDep

router = APIRouter(tags=["system"])


@router.get("/system/status")
def system_status(session: SessionDep, _user: CurrentUser) -> dict:
    flags = list_flags(session)
    return {
        "components": [asdict(c) for c in system_components()],
        "flags": flags,
    }