from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from pydantic import EmailStr
from sqlalchemy import Column, JSON, Text
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class UserRole(str, Enum):
    store_owner = "store_owner"
    media_buyer = "media_buyer"
    operator = "operator"
    admin = "admin"


class RecommendationStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class Token(SQLModel):
    access_token: str
    token_type: str = "bearer"


class TokenPayload(SQLModel):
    sub: str | None = None


class Message(SQLModel):
    message: str


class UserBase(SQLModel):
    email: EmailStr = Field(unique=True, index=True, max_length=255)
    full_name: str | None = Field(default=None, max_length=255)
    is_active: bool = True
    role: UserRole = Field(default=UserRole.operator)
    is_superuser: bool = False


class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)


class User(UserBase, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    hashed_password: str
    created_at: datetime | None = Field(default_factory=utcnow)


class UserPublic(UserBase):
    id: uuid.UUID
    created_at: datetime | None = None


class Tenant(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    name: str = Field(max_length=255)
    slug: str = Field(unique=True, index=True, max_length=64)
    created_at: datetime | None = Field(default_factory=utcnow)


class Store(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    tenant_id: uuid.UUID = Field(foreign_key="tenant.id", index=True)
    name: str = Field(max_length=255)
    slug: str = Field(index=True, max_length=64)
    currency: str = Field(default="EGP", max_length=8)
    weekly_budget: float = Field(default=0.0)
    created_at: datetime | None = Field(default_factory=utcnow)


class StoreMembership(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    tenant_id: uuid.UUID = Field(foreign_key="tenant.id", index=True)
    store_id: uuid.UUID = Field(foreign_key="store.id", index=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    role: UserRole = Field(default=UserRole.media_buyer)


class AuditLog(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    tenant_id: uuid.UUID = Field(foreign_key="tenant.id", index=True)
    store_id: uuid.UUID | None = Field(default=None, foreign_key="store.id")
    user_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    action: str = Field(max_length=128)
    resource_type: str = Field(max_length=64)
    resource_id: str | None = Field(default=None, max_length=128)
    details: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime | None = Field(default_factory=utcnow)


class FeatureFlag(SQLModel, table=True):
    key: str = Field(primary_key=True, max_length=32)
    value: str = Field(max_length=32)
    updated_at: datetime | None = Field(default_factory=utcnow)


class ConnectorConfig(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    tenant_id: uuid.UUID = Field(foreign_key="tenant.id", index=True)
    store_id: uuid.UUID = Field(foreign_key="store.id", index=True)
    name: str = Field(max_length=64)
    credentials_encrypted: str = Field(sa_column=Column(Text))
    last_sync_at: datetime | None = None
    meta: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))


class IngestBatch(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    tenant_id: uuid.UUID = Field(foreign_key="tenant.id", index=True)
    store_id: uuid.UUID = Field(foreign_key="store.id", index=True)
    kind: str = Field(max_length=32)
    filename: str | None = None
    row_count: int = 0
    errors: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    created_at: datetime | None = Field(default_factory=utcnow)


class StoreDataSnapshot(SQLModel, table=True):
    """Canonical connector payload per store (orders, inventory, ads, shipments)."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    tenant_id: uuid.UUID = Field(foreign_key="tenant.id", index=True)
    store_id: uuid.UUID = Field(foreign_key="store.id", index=True)
    payload: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    updated_at: datetime | None = Field(default_factory=utcnow)


class WeeklyPlan(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    tenant_id: uuid.UUID = Field(foreign_key="tenant.id", index=True)
    store_id: uuid.UUID = Field(foreign_key="store.id", index=True)
    week_start: str = Field(max_length=10)
    decision: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime | None = Field(default_factory=utcnow)


class Recommendation(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    tenant_id: uuid.UUID = Field(foreign_key="tenant.id", index=True)
    store_id: uuid.UUID = Field(foreign_key="store.id", index=True)
    week_start: str = Field(max_length=10)
    ad_set_id: str = Field(max_length=128)
    status: RecommendationStatus = Field(default=RecommendationStatus.pending)
    payload: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    note: str | None = Field(default=None, max_length=2000)
    created_at: datetime | None = Field(default_factory=utcnow)
    resolved_at: datetime | None = None


class ChangelogEntry(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    tenant_id: uuid.UUID = Field(foreign_key="tenant.id", index=True)
    store_id: uuid.UUID = Field(foreign_key="store.id", index=True)
    user_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    action: str = Field(max_length=64)
    summary_ar: str = Field(max_length=2000)
    details: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime | None = Field(default_factory=utcnow)


class ClientMessage(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    tenant_id: uuid.UUID = Field(foreign_key="tenant.id", index=True)
    store_id: uuid.UUID = Field(foreign_key="store.id", index=True)
    user_id: uuid.UUID = Field(foreign_key="user.id")
    message: str = Field(sa_column=Column(Text))
    constraints: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    guard_result: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    status: str = Field(default="pending_approval", max_length=32)
    created_at: datetime | None = Field(default_factory=utcnow)


class Lead(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    name: str = Field(max_length=255)
    phone: str = Field(max_length=32)
    store_url: str | None = Field(default=None, max_length=512)
    track: str = Field(max_length=32)
    created_at: datetime | None = Field(default_factory=utcnow)


class StoreStateCache(SQLModel, table=True):
    tenant_id: uuid.UUID = Field(foreign_key="tenant.id", index=True)
    store_id: uuid.UUID = Field(foreign_key="store.id", primary_key=True)
    state: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    updated_at: datetime | None = Field(default_factory=utcnow)