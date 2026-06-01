"""Add timeout_minutes column to tasks

Revision ID: 005_add_timeout_minutes
Revises: 004_add_schedules_table
Create Date: 2026-03-16

Adds:
- timeout_minutes column to tasks table for per-task timeout configuration
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "005_add_timeout_minutes"
down_revision: Union[str, None] = "004_add_schedules_table"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("timeout_minutes", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("tasks", "timeout_minutes")
