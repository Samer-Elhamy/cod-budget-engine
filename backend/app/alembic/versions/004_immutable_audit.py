"""Prevent mutation or deletion of audit and changelog records.

Revision ID: 004_immutable_audit
Revises: 003_identity_scoped_rls
"""

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "004_immutable_audit"
down_revision: Union[str, None] = "003_identity_scoped_rls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute(
        text(
            """
            CREATE OR REPLACE FUNCTION reject_audit_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'audit records are append-only';
            END;
            $$ LANGUAGE plpgsql;
            """
        )
    )
    for table in ("auditlog", "changelogentry"):
        op.execute(text(f'DROP TRIGGER IF EXISTS immutable_audit_record ON "{table}"'))
        op.execute(
            text(
                f'CREATE TRIGGER immutable_audit_record '
                f'BEFORE UPDATE OR DELETE ON "{table}" '
                "FOR EACH ROW EXECUTE FUNCTION reject_audit_mutation()"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for table in ("auditlog", "changelogentry"):
        op.execute(text(f'DROP TRIGGER IF EXISTS immutable_audit_record ON "{table}"'))
    op.execute(text("DROP FUNCTION IF EXISTS reject_audit_mutation()"))
