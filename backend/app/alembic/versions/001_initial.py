"""Create the SQLModel schema.

Revision ID: 001_initial
Revises:
"""

from typing import Sequence, Union

from alembic import op
from sqlmodel import SQLModel

from backend.app import models  # noqa: F401 — register all table models

revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    SQLModel.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    SQLModel.metadata.drop_all(bind=op.get_bind())
