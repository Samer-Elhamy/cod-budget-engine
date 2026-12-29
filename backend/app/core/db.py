from __future__ import annotations

from collections.abc import Generator
from contextvars import ContextVar
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import event, text
from sqlmodel import Session, create_engine

from backend.app.core.config import settings

connect_args: dict = {}
if settings.is_sqlite:
    connect_args = {"check_same_thread": False}

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=not settings.is_sqlite,
)

tenant_context: ContextVar[str | None] = ContextVar("tenant_id", default=None)
user_context: ContextVar[str | None] = ContextVar("user_id", default=None)
admin_context: ContextVar[bool] = ContextVar("is_admin", default=False)


def init_db() -> None:
    """Apply the canonical Alembic schema instead of bypassing migrations."""
    repo_root = Path(__file__).resolve().parents[3]
    alembic_config = Config(str(repo_root / "alembic.ini"))
    command.upgrade(alembic_config, "head")


def _is_postgres(session: Session) -> bool:
    return session.get_bind().dialect.name == "postgresql"


def set_auth_context(session: Session, user_id: str, *, is_admin: bool) -> None:
    user_context.set(user_id)
    admin_context.set(is_admin)
    tenant_context.set(None)
    if _is_postgres(session):
        session.execute(
            text(
                "SELECT set_config('app.user_id', :uid, true), "
                "set_config('app.is_admin', :admin, true), "
                "set_config('app.tenant_id', '', true)"
            ),
            {"uid": user_id, "admin": "true" if is_admin else "false"},
        )


def set_tenant_context(
    session: Session,
    tenant_id: str,
    *,
    is_admin: bool = False,
) -> None:
    tenant_context.set(tenant_id)
    admin_context.set(is_admin)
    if _is_postgres(session):
        session.execute(
            text(
                "SELECT set_config('app.tenant_id', :tid, true), "
                "set_config('app.is_admin', :admin, true)"
            ),
            {"tid": tenant_id, "admin": "true" if is_admin else "false"},
        )


def set_system_context(session: Session) -> None:
    user_context.set("system")
    admin_context.set(True)
    tenant_context.set(None)
    if _is_postgres(session):
        session.execute(
            text(
                "SELECT set_config('app.user_id', 'system', true), "
                "set_config('app.is_admin', 'true', true), "
                "set_config('app.tenant_id', '', true)"
            )
        )


def get_db() -> Generator[Session]:
    tenant_token = tenant_context.set(None)
    user_token = user_context.set(None)
    admin_token = admin_context.set(False)
    try:
        with Session(engine) as session:
            yield session
    finally:
        tenant_context.reset(tenant_token)
        user_context.reset(user_token)
        admin_context.reset(admin_token)


@event.listens_for(Session, "after_begin")
def _set_rls_context(session, _transaction, connection):  # type: ignore[no-untyped-def]
    if connection.dialect.name != "postgresql":
        return
    connection.execute(
        text(
            "SELECT set_config('app.user_id', :uid, true), "
            "set_config('app.is_admin', :admin, true), "
            "set_config('app.tenant_id', :tid, true)"
        ),
        {
            "uid": user_context.get() or "",
            "admin": "true" if admin_context.get() else "false",
            "tid": tenant_context.get() or "",
        },
    )
