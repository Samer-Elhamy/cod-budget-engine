from __future__ import annotations

import uuid
from collections.abc import Collection

from fastapi import HTTPException, status
from sqlmodel import Session, select

from backend.app.core.db import set_tenant_context
from backend.app.models import Store, StoreMembership, User, UserRole


def user_can_access_store(
    session: Session,
    user: User,
    store_id: uuid.UUID,
    *,
    allowed_roles: Collection[UserRole] | None = None,
) -> Store:
    store = session.get(Store, store_id)
    if not store:
        raise HTTPException(status_code=404, detail="المتجر غير موجود")

    is_admin = user.is_superuser or user.role == UserRole.admin
    membership = None
    if not is_admin:
        membership = session.exec(
            select(StoreMembership).where(
                StoreMembership.user_id == user.id,
                StoreMembership.store_id == store_id,
                StoreMembership.tenant_id == store.tenant_id,
            )
        ).first()
        if not membership:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المتجر غير موجود")
        if allowed_roles is not None and membership.role not in allowed_roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="دور المستخدم لا يسمح بهذا الإجراء")

    set_tenant_context(session, str(store.tenant_id), is_admin=is_admin)
    return store


def stores_for_user(session: Session, user: User) -> list[Store]:
    if user.is_superuser or user.role == UserRole.admin:
        return list(session.exec(select(Store)).all())

    store_ids = session.exec(
        select(StoreMembership.store_id).where(StoreMembership.user_id == user.id)
    ).all()
    if not store_ids:
        return []
    return list(session.exec(select(Store).where(Store.id.in_(store_ids))).all())
