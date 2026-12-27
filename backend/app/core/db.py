from __future__ import annotations

from collections.abc import Generator
from contextvars import ContextVar

from sqlalchemy import event, text
from sqlmodel import Session, SQLModel, create_engine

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


def init_db() -> None:
    SQLModel.metadata.create_all(engine)


def get_db() -> Generator[Session]:
    with Session(engine) as session:
        tid = tenant_context.get()
        if tid and not settings.is_sqlite:
            session.execute(
                text("SELECT set_config('app.tenant_id', :tid, true)"),
                {"tid": tid},
            )
        yield session


if not settings.is_sqlite:

    @event.listens_for(Session, "after_begin")
    def _set_tenant_rls(session, _transaction, connection):  # type: ignore[no-untyped-def]
        tid = tenant_context.get()
        if tid and connection.dialect.name != "sqlite":
            connection.execute(
                text("SELECT set_config('app.tenant_id', :tid, true)"),
                {"tid": tid},
            )