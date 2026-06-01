"""Add completion_status column to tasks

Revision ID: 008
Revises: 007
Create Date: 2026-03-30
"""

from alembic import op
import sqlalchemy as sa

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "tasks",
        sa.Column("completion_status", sa.Text(), nullable=True),
    )


def downgrade():
    op.drop_column("tasks", "completion_status")
