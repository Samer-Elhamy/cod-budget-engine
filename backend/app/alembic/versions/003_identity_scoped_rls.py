"""Scope PostgreSQL RLS to authenticated users and their tenant memberships."""

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "003_identity_scoped_rls"
down_revision: Union[str, None] = "002_enable_rls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_TABLES = [
    "store", "storemembership", "auditlog", "connectorconfig", "ingestbatch",
    "storedatasnapshot", "weeklyplan", "recommendation", "changelogentry",
    "clientmessage", "storestatecache",
]
STORE_SCOPED_TABLES = {
    "auditlog", "connectorconfig", "ingestbatch", "storedatasnapshot",
    "weeklyplan", "recommendation", "changelogentry", "clientmessage",
    "storestatecache",
}


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    for table in TENANT_TABLES:
        op.execute(text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
        op.execute(text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))

        if table == "storemembership":
            using_clause = (
                "current_setting('app.is_admin', true) = 'true' "
                "OR user_id::text = current_setting('app.user_id', true)"
            )
            check_clause = "current_setting('app.is_admin', true) = 'true'"
        elif table == "store":
            using_clause = (
                "current_setting('app.is_admin', true) = 'true' "
                "OR tenant_id::text = current_setting('app.tenant_id', true) "
                "OR EXISTS (SELECT 1 FROM storemembership sm "
                "WHERE sm.store_id = store.id "
                "AND sm.user_id::text = current_setting('app.user_id', true))"
            )
            check_clause = (
                "current_setting('app.is_admin', true) = 'true' "
                "OR tenant_id::text = current_setting('app.tenant_id', true)"
            )
        else:
            using_clause = (
                "current_setting('app.is_admin', true) = 'true' "
                "OR tenant_id::text = current_setting('app.tenant_id', true)"
            )
            check_clause = (
                "current_setting('app.is_admin', true) = 'true' "
                "OR tenant_id::text = current_setting('app.tenant_id', true)"
            )
            if table in STORE_SCOPED_TABLES:
                using_clause += (
                    f" OR ({table}.store_id IS NOT NULL AND EXISTS "
                    "(SELECT 1 FROM storemembership sm "
                    f"WHERE sm.store_id = {table}.store_id "
                    "AND sm.user_id::text = current_setting('app.user_id', true)))"
                )
                check_clause += (
                    f" AND ({table}.store_id IS NULL OR EXISTS "
                    f"(SELECT 1 FROM store s WHERE s.id = {table}.store_id "
                    f"AND s.tenant_id = {table}.tenant_id))"
                )

        op.execute(
            text(
                f'CREATE POLICY tenant_isolation ON "{table}" '
                f"USING ({using_clause}) WITH CHECK ({check_clause})"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for table in TENANT_TABLES:
        op.execute(text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))
        op.execute(
            text(
                f'CREATE POLICY tenant_isolation ON "{table}" '
                "USING (tenant_id::text = current_setting('app.tenant_id', true)) "
                "WITH CHECK (tenant_id::text = current_setting('app.tenant_id', true))"
            )
        )
        op.execute(text(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY'))
