"""`sage job` command group (legacy alias for `sage task`).

The three commands here are defined at module level so the `task` group
in main.py can re-attach them as its primary surface — `sage job` is
kept hidden for back-compat, `sage task` is the documented spelling.
"""

import json
from pathlib import Path

import click
import requests

from sage_cli import ui
from sage_cli._helpers import _find_by_prefix
from sage_cli.discovery import discover_server


@click.command(name="cancel")
@click.argument("task_id", required=False)
@click.option(
    "--all", "cancel_all", is_flag=True, help="Cancel all tasks for the project"
)
@click.option("--server", help="Sage Server URL")
def job_cancel(task_id, cancel_all, server):
    """Cancel a running job task.

    If --all is given, TASK_ID is treated as a project name and all its
    tasks are cancelled. If TASK_ID is omitted, cancels the most recent
    task from the current project.
    """
    if not server:
        server = discover_server()
        if not server:
            click.echo("Error: Could not discover Sage Server.")
            return

    if cancel_all:
        if not task_id:
            click.echo("Error: Project name is required with --all.")
            return
        try:
            r = requests.post(f"{server}/projects/{task_id}/cancel")
            if r.status_code == 200:
                data = r.json()
                cancelled = data.get("cancelled", 0)
                click.echo(
                    f"[OK] Cancelled {cancelled} task(s) for project '{task_id}'."
                )
            else:
                click.echo(f"[ERROR] Failed to cancel tasks: {r.text}")
        except Exception as e:
            click.echo(f"[ERROR] Network error: {e}")
        return

    if not task_id:
        state_path = Path(".sage/state")
        if state_path.exists():
            with open(state_path, "r") as f:
                state = json.load(f)
                task_id = state.get("last_task_id")

    if not task_id:
        click.echo(
            "Error: No task ID provided and no recent task found in local state."
        )
        return

    if len(task_id) < 32:
        try:
            r_list = requests.get(f"{server}/tasks", params={"limit": 100})
            if r_list.status_code == 200:
                tasks = r_list.json().get("data", [])
                match = _find_by_prefix(
                    tasks, task_id, id_field="task_id", name_field="job_name"
                )
                if match:
                    task_id = match["task_id"]
        except Exception as e:
            click.echo(f"Error: {e}")

    try:
        r = requests.post(f"{server}/tasks/{task_id}/cancel")
        if r.status_code == 200:
            click.echo(f"[OK] Job task {task_id} marked for cancellation.")
        elif r.status_code == 404:
            click.echo(f"[ERROR] Task {task_id} not found.")
        else:
            click.echo(f"[ERROR] Failed to cancel task: {r.text}")
    except Exception as e:
        click.echo(f"[ERROR] Network error: {e}")


@click.command(name="list")
@click.option("--project", help="Filter by project name")
@click.option("--limit", default=20, help="Number of jobs to show")
@click.option("--status", "status_filter", help="Filter by status")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
@click.option("--server", help="Sage Server URL")
def job_list(project, limit, status_filter, as_json, server):
    """List recent jobs across the network."""
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    try:
        params = {"limit": limit}
        if project:
            params["project_name"] = project

        r = requests.get(f"{server}/tasks", params=params)
        if r.status_code == 200:
            data = r.json().get("data", [])
            if status_filter:
                data = [
                    t
                    for t in data
                    if t.get("status", "").upper() == status_filter.upper()
                ]
            if as_json:
                click.echo(ui.format_json(data))
                return
            if not data:
                ui.info("No jobs found.")
                return
            title = f"Jobs (limit: {limit})"
            if status_filter:
                title += f" [status={status_filter.upper()}]"
            ui.print_task_table(data, title=title)
        else:
            ui.error(f"Error fetching jobs: {r.status_code}")
    except Exception as e:
        ui.error(f"Failed to connect to server: {e}")


@click.command(name="show")
@click.argument("task_id")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
@click.option("--server", help="Sage Server URL")
def job_show(task_id, as_json, server):
    """Show detailed information about a specific job task."""
    if not server:
        server = discover_server()
        if not server:
            ui.error("Could not discover Sage Server.")
            return

    try:
        if len(task_id) < 32:
            r_list = requests.get(f"{server}/tasks", params={"limit": 100})
            if r_list.status_code == 200:
                tasks = r_list.json().get("data", [])
                match = _find_by_prefix(
                    tasks, task_id, id_field="task_id", name_field="job_name"
                )
                if match:
                    task_id = match["task_id"]

        r = requests.get(f"{server}/tasks/status", params={"task_id": task_id})
        if r.status_code == 200:
            task = r.json().get("data", {})
            if as_json:
                click.echo(ui.format_json(task))
                return

            if task.get("master_key"):
                try:
                    cr = requests.get(f"{server}/tasks/{task['task_id']}/children")
                    if cr.status_code == 200:
                        task["_children"] = cr.json().get("data", [])
                except Exception:
                    pass

            parent_id = task.get("parent_task_id")
            if parent_id:
                try:
                    pr = requests.get(
                        f"{server}/tasks/status", params={"task_id": parent_id}
                    )
                    if pr.status_code == 200:
                        parent = pr.json().get("data", {})
                        task["_parent_name"] = parent.get("job_name", "")
                except Exception:
                    pass

            node_id = task.get("assigned_node_id")
            if node_id:
                try:
                    hr = requests.get(f"{server}/hosts")
                    if hr.status_code == 200:
                        for h in hr.json().get("data", []):
                            if h.get("worker_id") == node_id:
                                task["_node_hostname"] = h.get("hostname")
                                break
                except Exception:
                    pass

            ui.print_job_detail(task)
        elif r.status_code == 404:
            ui.error(f"Task {task_id} not found.")
        else:
            ui.error(f"Error fetching task: {r.status_code}")
    except Exception as e:
        ui.error(f"Failed to connect to server: {e}")


def register(cli) -> None:
    @cli.group(hidden=True)
    def job():
        """Manage tasks. Use 'sage task' instead."""

    job.add_command(job_cancel)
    job.add_command(job_list)
    job.add_command(job_show)
