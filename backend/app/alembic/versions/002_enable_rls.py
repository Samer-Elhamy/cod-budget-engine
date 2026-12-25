"""enable row level security on tenant tables

Revision ID: 002_enable_rls
Revises: 001_initial
"""

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "002_enable_rls"
down_revision: Union[str, None] = "001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_TABLES = [
    "store",
    "storemembership",
    "auditlog",
    "connectorconfig",
    "ingestbatch",
    "storedatasnapshot",
    "weeklyplan",
    "recommendation",
    "changelogentry",
    "clientmessage",
    "storestatecache",
]


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for table in TENANT_TABLES:
        op.execute(text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
        op.execute(text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))
        op.execute(
            text(
                f"""
                CREATE POLICY tenant_isolation ON "{table}"
                USING (tenant_id::text = current_setting('app.tenant_id', true))
                """
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for table in TENANT_TABLES:
        op.execute(text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))
        op.execute(text(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY'))