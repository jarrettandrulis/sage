"""Add labels affinity and vram tracking

Revision ID: 002_add_labels_affinity_and_vram
Revises: 001_initial
Create Date: 2026-02-10

Adds:
- hosts.available_vram_gb
- hosts.labels
- tasks.required_vram_gb
- tasks.affinity
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "002_add_labels_affinity_and_vram"
down_revision: Union[str, None] = "001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add columns to hosts table
    op.add_column("hosts", sa.Column("available_vram_gb", sa.Float()))
    op.add_column("hosts", sa.Column("labels", sa.Text()))

    # Add columns to tasks table
    # Note: required_vram_gb might already exist in _create_tables but not in 001_initial
    # op.add_column will fail if it exists. But we should follow Alembic state.
    # In a real scenario we'd use 'if not exists' or inspect.
    op.add_column("tasks", sa.Column("required_vram_gb", sa.Float()))
    op.add_column("tasks", sa.Column("affinity", sa.Text()))


def downgrade() -> None:
    op.drop_column("tasks", "affinity")
    op.drop_column("tasks", "required_vram_gb")
    op.drop_column("hosts", "labels")
    op.drop_column("hosts", "available_vram_gb")
