"""Restrict tenant rows to the authenticated user's store memberships.

The previous policy allowed every row whose tenant_id matched app.tenant_id.
Since membership is store-specific, that widened database access to sibling
stores in the same tenant. This migration retains tenant matching and requires
an explicit membership for the row's store.
"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "006_store_membership_scoped_rls"
down_revision: Union[str, None] = "005_runtime_role_grants"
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
        op.execute(text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
        op.execute(text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
        op.execute(text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))

        if table == "storemembership":
            using_clause = (
                "current_setting('app.is_admin', true) = 'true' "
                "OR user_id::text = current_setting('app.user_id', true)"
            )
            check_clause = "current_setting('app.is_admin', true) = 'true'"
        elif table == "store":
            membership = (
                "EXISTS (SELECT 1 FROM storemembership sm "
                "WHERE sm.store_id = store.id "
                "AND sm.tenant_id = store.tenant_id "
                "AND sm.user_id::text = current_setting('app.user_id', true))"
            )
            using_clause = f"current_setting('app.is_admin', true) = 'true' OR {membership}"
            check_clause = f"current_setting('app.is_admin', true) = 'true' OR {membership}"
        else:
            membership = (
                f"EXISTS (SELECT 1 FROM storemembership sm "
                f"WHERE sm.tenant_id = {table}.tenant_id "
                "AND sm.user_id::text = current_setting('app.user_id', true) "
            )
            if table in STORE_SCOPED_TABLES:
                membership += (
                    f"AND {table}.store_id IS NOT NULL "
                    f"AND sm.store_id = {table}.store_id)"
                )
            else:
                membership += ")"
            using_clause = f"current_setting('app.is_admin', true) = 'true' OR {membership}"
            check_clause = f"current_setting('app.is_admin', true) = 'true' OR {membership}"

        op.execute(text(
            f'CREATE POLICY tenant_isolation ON "{table}" '
            f"USING ({using_clause}) WITH CHECK ({check_clause})"
        ))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    # Restore the previous identity + tenant-scoped policy from revision 003.
    store_scoped = {
        "auditlog", "connectorconfig", "ingestbatch", "storedatasnapshot",
        "weeklyplan", "recommendation", "changelogentry", "clientmessage",
        "storestatecache",
    }
    for table in TENANT_TABLES:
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
            check_clause = using_clause
            if table in store_scoped:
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
        op.execute(text(
            f'CREATE POLICY tenant_isolation ON "{table}" '
            f"USING ({using_clause}) WITH CHECK ({check_clause})"
        ))
        op.execute(text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
