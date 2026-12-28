from __future__ import annotations

from fastapi import APIRouter

from backend.app.api.deps import CurrentUser, SessionDep
from backend.app.core.integrations import system_components
from backend.app.services.flags import list_flags

router = APIRouter(tags=["system"])


@router.get("/system/status")
def system_status(session: SessionDep, _user: CurrentUser) -> list[dict]:
    flags = list_flags(session)
    return [
        {
            "component": component.name,
            "status": component.status,
            "flag": flags.get(component.name, component.flag_value),
            "version": component.version,
        }
        for component in system_components()
    ]
