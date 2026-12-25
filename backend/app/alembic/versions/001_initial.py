"""initial schema

Revision ID: 001_initial
Revises:
"""

from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Tables created via SQLModel metadata in dev/tests; migration hook for CI postgres.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        pass


def downgrade() -> None:
    pass