"""Add schedules table

Revision ID: 004_add_schedules_table
Revises: 003_add_last_notified_status
Create Date: 2026-03-11

Adds:
- schedules table for cron/recurring tasks
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "004_add_schedules_table"
down_revision: Union[str, None] = "003_add_last_notified_status"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "schedules",
        sa.Column("schedule_id", sa.Text(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("project_name", sa.Text()),
        sa.Column("cron_expression", sa.Text(), nullable=False),
        sa.Column("job_template", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true"),
        sa.Column("last_run_at", sa.DateTime()),
        sa.Column("next_run_at", sa.DateTime()),
        sa.Column("run_count", sa.Integer(), server_default="0"),
        sa.Column("max_runs", sa.Integer()),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.create_index("idx_schedules_active", "schedules", ["is_active"])
    op.create_index("idx_schedules_next_run", "schedules", ["next_run_at"])


def downgrade() -> None:
    op.drop_index("idx_schedules_next_run")
    op.drop_index("idx_schedules_active")
    op.drop_table("schedules")
