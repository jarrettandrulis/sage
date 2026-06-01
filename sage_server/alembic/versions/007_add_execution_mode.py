"""Add execution_mode column to tasks

Revision ID: 007
Revises: 006
Create Date: 2026-03-22
"""

from alembic import op
import sqlalchemy as sa

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "tasks",
        sa.Column(
            "execution_mode",
            sa.Text(),
            nullable=False,
            server_default="container",
        ),
    )


def downgrade():
    op.drop_column("tasks", "execution_mode")
