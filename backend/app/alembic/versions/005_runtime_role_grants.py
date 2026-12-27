"""Grant a non-superuser runtime role access to application tables."""

import os
import re
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "005_runtime_role_grants"
down_revision: Union[str, None] = "004_immutable_audit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    role = os.getenv("APP_DB_ROLE", "cod_app")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", role):
        raise ValueError("APP_DB_ROLE must be a simple PostgreSQL role name.")
    op.execute(text(f'GRANT CONNECT ON DATABASE "{bind.engine.url.database}" TO "{role}"'))
    op.execute(text(f'GRANT USAGE ON SCHEMA public TO "{role}"'))
    op.execute(text(f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "{role}"'))
    op.execute(text(f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "{role}"'))
    op.execute(text(f'ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "{role}"'))
    op.execute(text(f'ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO "{role}"'))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    role = os.getenv("APP_DB_ROLE", "cod_app")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", role):
        raise ValueError("APP_DB_ROLE must be a simple PostgreSQL role name.")
    op.execute(text(f'REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM "{role}"'))
    op.execute(text(f'REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM "{role}"'))
