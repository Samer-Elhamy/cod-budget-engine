from __future__ import annotations

import uuid
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jwt.exceptions import InvalidTokenError
from pydantic import ValidationError
from sqlmodel import Session

from backend.app.core import security
from backend.app.core.config import settings
from backend.app.core.db import get_db, set_auth_context
from backend.app.models import TokenPayload, User, UserRole

oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_V1_STR}/login/access-token")

SessionDep = Annotated[Session, Depends(get_db)]
TokenDep = Annotated[str, Depends(oauth2_scheme)]


def get_current_user(session: SessionDep, token: TokenDep) -> User:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[security.ALGORITHM])
        token_data = TokenPayload(**payload)
    except (InvalidTokenError, ValidationError) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="تعذر التحقق من الجلسة") from exc
    if not token_data.sub:
        raise HTTPException(status_code=403, detail="رمز غير صالح")
    try:
        user_id = uuid.UUID(str(token_data.sub))
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="رمز غير صالح") from exc
    user = session.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود أو غير مفعّل")

    set_auth_context(
        session,
        str(user.id),
        is_admin=user.is_superuser or user.role == UserRole.admin,
    )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> User:
    if not (user.is_superuser or user.role == UserRole.admin):
        raise HTTPException(status_code=403, detail="يتطلب صلاحية مدير")
    return user
