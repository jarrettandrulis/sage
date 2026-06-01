"""Add master task support (parent_task_id, master_key)

Revision ID: 006
Revises: 005
Create Date: 2026-03-18
"""

from alembic import op
import sqlalchemy as sa

revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tasks", sa.Column("parent_task_id", sa.Text(), nullable=True))
    op.add_column("tasks", sa.Column("master_key", sa.Text(), nullable=True))
    op.create_index("idx_tasks_parent", "tasks", ["parent_task_id"])


def downgrade():
    op.drop_index("idx_tasks_parent")
    op.drop_column("tasks", "master_key")
    op.drop_column("tasks", "parent_task_id")
