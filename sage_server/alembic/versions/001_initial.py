"""Initial Sage Server schema

Revision ID: 001_initial
Revises:
Create Date: 2026-02-04

Creates the initial database schema for Sage Server:
- hosts: Worker node registration and status
- config: Key-value configuration storage
- tasks: Task queue and status tracking
- jobs_metadata: Project versioning and package locations
- secrets: Project-scoped secret storage
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Hosts table - worker node registration
    op.create_table(
        "hosts",
        sa.Column("worker_id", sa.Text(), primary_key=True),
        sa.Column("last_checkin", sa.DateTime()),
        sa.Column("is_active", sa.Boolean()),
        sa.Column("ip_address", sa.Text()),
        sa.Column("hostname", sa.Text()),
        sa.Column("ram_gb", sa.Float()),
        sa.Column("vram_gb", sa.Float()),
        sa.Column("storage_gb", sa.Float()),
        sa.Column("cpu_cores", sa.Integer()),
        sa.Column("gpu_class", sa.Text()),
        sa.Column("gpu_manufacturer", sa.Text()),
        sa.Column("cpu_speed_ghz", sa.Float()),
        sa.Column("gpu_speed_mhz", sa.Float()),
        sa.Column("memory_bandwidth_gbps", sa.Float()),
        sa.Column("additional_info", sa.Text()),
        sa.Column("sagent_version", sa.Text()),
    )
    op.create_index("idx_hosts_active", "hosts", ["is_active"])

    # Config table - key-value configuration
    op.create_table(
        "config",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("value", sa.Text()),
        sa.Column("updated_at", sa.DateTime()),
    )

    # Tasks table - task queue
    op.create_table(
        "tasks",
        sa.Column("task_id", sa.Text(), primary_key=True),
        sa.Column("job_name", sa.Text()),
        sa.Column("project_name", sa.Text()),
        sa.Column("status", sa.Text()),
        sa.Column("exit_code", sa.Integer()),
        sa.Column("assigned_node_id", sa.Text()),
        sa.Column("package_location", sa.Text()),
        sa.Column("type", sa.Text(), server_default="JOB"),
        sa.Column("count", sa.Integer(), server_default="1"),
        sa.Column("required_cpu_cores", sa.Integer()),
        sa.Column("required_ram_gb", sa.Float()),
        sa.Column("required_gpu_type", sa.Text()),
        sa.Column("priority", sa.Integer(), server_default="0"),
        sa.Column("volumes", sa.Text()),
        sa.Column("artifacts", sa.Text()),
        sa.Column("max_retries", sa.Integer(), server_default="0"),
        sa.Column("retry_count", sa.Integer(), server_default="0"),
        sa.Column("retry_delay_seconds", sa.Integer(), server_default="5"),
        sa.Column("progress", sa.Integer()),
        sa.Column("progress_message", sa.Text()),
        sa.Column("heartbeat", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime()),
    )
    op.create_index("idx_tasks_status", "tasks", ["status"])
    op.create_index("idx_tasks_project", "tasks", ["project_name"])
    op.create_index("idx_tasks_node", "tasks", ["assigned_node_id"])

    # Jobs metadata table - project versioning
    op.create_table(
        "jobs_metadata",
        sa.Column("project_name", sa.Text(), primary_key=True),
        sa.Column("latest_hash", sa.Text()),
        sa.Column("package_url", sa.Text()),
        sa.Column("version", sa.Integer()),
        sa.Column("updated_at", sa.DateTime()),
    )

    # Secrets table - project-scoped secrets
    op.create_table(
        "secrets",
        sa.Column("project_name", sa.Text(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("value", sa.Text()),
        sa.Column("updated_at", sa.DateTime()),
        sa.PrimaryKeyConstraint("project_name", "key"),
    )


def downgrade() -> None:
    op.drop_table("secrets")
    op.drop_table("jobs_metadata")
    op.drop_index("idx_tasks_node", table_name="tasks")
    op.drop_index("idx_tasks_project", table_name="tasks")
    op.drop_index("idx_tasks_status", table_name="tasks")
    op.drop_table("tasks")
    op.drop_table("config")
    op.drop_index("idx_hosts_active", table_name="hosts")
    op.drop_table("hosts")
