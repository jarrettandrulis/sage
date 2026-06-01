"""Add last_notified_status to tasks

Revision ID: 003_add_last_notified_status
Revises: 002_add_labels_affinity_and_vram
Create Date: 2026-02-10

Adds:
- tasks.last_notified_status
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "003_add_last_notified_status"
down_revision: Union[str, None] = "002_add_labels_affinity_and_vram"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("last_notified_status", sa.Text()))


def downgrade() -> None:
    op.drop_column("tasks", "last_notified_status")
