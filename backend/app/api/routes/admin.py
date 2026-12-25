from __future__ import annotations

from typing import Literal

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from backend.app.api.deps import SessionDep, require_admin
from backend.app.models import User
from backend.app.services import flags as flag_service

router = APIRouter(prefix="/admin", tags=["admin"])


class FlagsUpdate(BaseModel):
    ENGINE: Literal["a2", "milp", "a"] | None = None
    TEAM: Literal["d0", "s", "s_plus"] | None = None


AdminUser = Annotated[User, Depends(require_admin)]


@router.get("/flags")
def get_flags(session: SessionDep, _admin: AdminUser) -> dict[str, str]:
    return flag_service.list_flags(session)


@router.put("/flags")
def put_flags(session: SessionDep, body: FlagsUpdate, _admin: AdminUser) -> dict[str, str]:
    if body.ENGINE:
        flag_service.set_flag(session, "ENGINE", body.ENGINE)
    if body.TEAM:
        flag_service.set_flag(session, "TEAM", body.TEAM)
    return flag_service.list_flags(session)