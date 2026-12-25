from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlmodel import Session, select

from backend.app.core.db import tenant_context
from backend.app.models import Store, StoreMembership, User, UserRole


def set_request_tenant(tenant_id: uuid.UUID) -> None:
    tenant_context.set(str(tenant_id))


def user_can_access_store(session: Session, user: User, store_id: uuid.UUID) -> Store:
    store = session.get(Store, store_id)
    if not store:
        raise HTTPException(status_code=404, detail="المتجر غير موجود")
    if user.is_superuser or user.role == UserRole.admin:
        set_request_tenant(store.tenant_id)
        return store
    membership = session.exec(
        select(StoreMembership).where(
            StoreMembership.user_id == user.id,
            StoreMembership.store_id == store_id,
        )
    ).first()
    if not membership:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="لا صلاحية لهذا المتجر")
    set_request_tenant(store.tenant_id)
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