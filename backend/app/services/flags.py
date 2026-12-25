from __future__ import annotations

from sqlmodel import Session, select

from backend.app.core.config import settings
from backend.app.models import FeatureFlag


def effective_engine(session: Session) -> str:
    if settings.ENGINE:
        return settings.ENGINE
    row = session.get(FeatureFlag, "ENGINE")
    return row.value if row else "a2"


def effective_team(session: Session) -> str:
    if settings.TEAM:
        return settings.TEAM
    row = session.get(FeatureFlag, "TEAM")
    return row.value if row else "d0"


def set_flag(session: Session, key: str, value: str) -> FeatureFlag:
    row = session.get(FeatureFlag, key)
    if row:
        row.value = value
    else:
        row = FeatureFlag(key=key, value=value)
        session.add(row)
    session.commit()
    session.refresh(row)
    return row


def list_flags(session: Session) -> dict[str, str]:
    rows = session.exec(select(FeatureFlag)).all()
    data = {r.key: r.value for r in rows}
    for key, default in (("ENGINE", "a2"), ("TEAM", "d0")):
        env = getattr(settings, key, None)
        if env:
            data[key] = env
        elif key not in data:
            data[key] = default
    return data