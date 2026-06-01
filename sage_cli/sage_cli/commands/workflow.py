"""`sage workflow` command group — inspect DAG workflows."""

import json
from pathlib import Path

import click
import requests

from sage_cli import ui
from sage_cli.discovery import discover_server


def register(cli) -> None:
    @cli.group()
    def workflow():
        """Manage Sage workflows (DAGs)."""

    @workflow.command(name="status")
    @click.argument("project_name", required=False)
    @click.option("--server", help="Sage Server URL")
    def workflow_status(project_name, server):
        """Show detailed progress of a workflow DAG."""
        if not project_name:
            state_path = Path(".sage/state")
            if state_path.exists():
                with open(state_path, "r") as f:
                    project_name = json.load(f).get("project_name")

        if not project_name:
            ui.error("Project name must be provided or run from within a project dir.")
            return

        if not server:
            server = discover_server()
            if not server:
                ui.error("Could not discover Sage Server.")
                return

        try:
            r = requests.get(f"{server}/tasks", params={"project_name": project_name})
            if r.status_code != 200:
                ui.error(f"Failed to fetch tasks: {r.text}")
                return

            tasks = r.json().get("data", [])
            if not tasks:
                ui.warning(f"No tasks found for project '{project_name}'.")
                return

            # Build node name lookup
            node_map = {}
            try:
                hr = requests.get(f"{server}/hosts")
                if hr.status_code == 200:
                    node_map = ui.build_node_map(hr.json().get("data", []))
            except Exception:
                pass

            ui.header(f"Workflow: {project_name}")
            click.echo(f"Server: {ui.dim(server)}")
            click.echo("-" * 60)

            # Find roots (no dependencies)
            roots = []
            for t in tasks:
                deps_raw = t.get("depends_on")
                deps = []
                if deps_raw:
                    try:
                        deps = (
                            json.loads(deps_raw)
                            if isinstance(deps_raw, str)
                            else deps_raw
                        )
                    except Exception:
                        pass

                if not deps:
                    roots.append(t)

            def print_task(task, indent="", visited=None):
                if visited is None:
                    visited = set()
                if task["task_id"] in visited:
                    return
                visited.add(task["task_id"])

                tid = task["task_id"][:8]
                name = task["job_name"]
                status = ui.style_status(task["status"])
                node_name = ui.resolve_node_name(task.get("assigned_node_id"), node_map)
                node = ui.dim(f"({node_name})") if task.get("assigned_node_id") else ""

                click.echo(f"{indent} {status} {ui.bold(name)} {ui.dim(tid)} {node}")

                # Find children
                children = []
                for t in tasks:
                    deps_raw = t.get("depends_on")
                    deps = []
                    if deps_raw:
                        try:
                            deps = (
                                json.loads(deps_raw)
                                if isinstance(deps_raw, str)
                                else deps_raw
                            )
                        except Exception:
                            pass

                    if any(d == task["task_id"] or d == task["job_name"] for d in deps):
                        children.append(t)

                for i, child in enumerate(children):
                    is_last = i == len(children) - 1
                    print_task(child, indent + ("└── " if is_last else "├── "), visited)

            for root in roots:
                print_task(root)

            click.echo()

        except Exception as e:
            ui.error(f"Error: {e}")
