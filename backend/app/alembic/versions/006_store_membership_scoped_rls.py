"""Require explicit store membership for store-scoped RLS rows.

Revision ID: 006_store_membership_scoped_rls
Revises: 005_runtime_role_grants
"""

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "006_store_membership_scoped_rls"
down_revision: Union[str, None] = "005_runtime_role_grants"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_TABLES = (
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
)
STORE_SCOPED_TABLES = (
    "connectorconfig",
    "ingestbatch",
    "storedatasnapshot",
    "weeklyplan",
    "recommendation",
    "changelogentry",
    "clientmessage",
    "storestatecache",
)


def _admin() -> str:
    return "current_setting('app.is_admin', true) = 'true'"


def _store_membership(table: str) -> str:
    return (
        "EXISTS (SELECT 1 FROM storemembership sm "
        f"WHERE sm.store_id = {table}.store_id "
        f"AND sm.tenant_id = {table}.tenant_id "
        "AND sm.user_id::text = current_setting('app.user_id', true))"
    )


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    for table in TENANT_TABLES:
        op.execute(text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
        op.execute(text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
        op.execute(text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))

        if table == "storemembership":
            using_clause = f"{_admin()} OR user_id::text = current_setting('app.user_id', true)"
            check_clause = _admin()
        elif table == "store":
            membership = (
                "EXISTS (SELECT 1 FROM storemembership sm "
                "WHERE sm.store_id = store.id AND sm.tenant_id = store.tenant_id "
                "AND sm.user_id::text = current_setting('app.user_id', true))"
            )
            using_clause = f"{_admin()} OR {membership}"
            check_clause = using_clause
        elif table == "auditlog":
            membership = (
                "EXISTS (SELECT 1 FROM storemembership sm "
                "WHERE sm.store_id = auditlog.store_id AND sm.tenant_id = auditlog.tenant_id "
                "AND sm.user_id::text = current_setting('app.user_id', true))"
            )
            using_clause = f"{_admin()} OR (store_id IS NOT NULL AND {membership})"
            check_clause = using_clause
        else:
            membership = _store_membership(table)
            using_clause = f"{_admin()} OR {membership}"
            check_clause = using_clause

        op.execute(text(
            f'CREATE POLICY tenant_isolation ON "{table}" '
            f"USING ({using_clause}) WITH CHECK ({check_clause})"
        ))


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    # Restore the prior tenant-scoped policy. Downgrading intentionally
    # removes the same-tenant store isolation introduced by this revision.
    for table in TENANT_TABLES:
        op.execute(text(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"'))
        if table == "storemembership":
            using_clause = f"{_admin()} OR user_id::text = current_setting('app.user_id', true)"
            check_clause = _admin()
        elif table == "store":
            using_clause = (
                f"{_admin()} OR tenant_id::text = current_setting('app.tenant_id', true) "
                "OR EXISTS (SELECT 1 FROM storemembership sm "
                "WHERE sm.store_id = store.id "
                "AND sm.user_id::text = current_setting('app.user_id', true))"
            )
            check_clause = f"{_admin()} OR tenant_id::text = current_setting('app.tenant_id', true)"
        else:
            using_clause = f"{_admin()} OR tenant_id::text = current_setting('app.tenant_id', true)"
            check_clause = using_clause
        op.execute(text(
            f'CREATE POLICY tenant_isolation ON "{table}" '
            f"USING ({using_clause}) WITH CHECK ({check_clause})"
        ))
        op.execute(text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
