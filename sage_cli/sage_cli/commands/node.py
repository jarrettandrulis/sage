"""`sage node` command group — list, inspect, label, cordon, reboot compute nodes."""

import json
import os
import subprocess
from pathlib import Path

import click
import requests

from sage_cli import ui
from sage_cli._helpers import _find_by_prefix
from sage_cli.discovery import discover_server


def register(cli) -> None:
    @cli.group()
    def node():
        """Manage compute nodes."""
        pass

    @node.command(name="list")
    @click.option("--server", help="Sage Server URL")
    def node_list(server):
        """List active compute nodes."""
        if not server:
            server = discover_server()
            if not server:
                click.echo("Error: Could not discover Sage Server.")
                return

        try:
            r = requests.get(f"{server}/hosts")
            if r.status_code == 200:
                data = r.json().get("data", [])
                if not data:
                    click.echo("No nodes registered yet.")
                    return

                # Fetch active tasks to compute per-node allocations
                task_counts = {}  # worker_id -> {count, cpu, ram, vram}
                try:
                    tr = requests.get(f"{server}/tasks", params={"limit": "1000"})
                    if tr.status_code == 200:
                        tasks = tr.json().get("data", [])
                        for t in tasks:
                            if t.get("status") in ("STARTED", "RUNNING"):
                                nid = t.get("assigned_node_id")
                                if nid:
                                    if nid not in task_counts:
                                        task_counts[nid] = {
                                            "count": 0,
                                            "cpu": 0,
                                            "ram": 0.0,
                                            "vram": 0.0,
                                        }
                                    task_counts[nid]["count"] += 1
                                    task_counts[nid]["cpu"] += t.get(
                                        "required_cpu_cores", 1
                                    )
                                    task_counts[nid]["ram"] += t.get(
                                        "required_ram_gb", 1.0
                                    )
                                    task_counts[nid]["vram"] += (
                                        t.get("required_vram_gb", 0) or 0
                                    )
                except Exception:
                    pass  # If task fetch fails, show zeros

                click.echo("\nRegistered Compute Nodes:")
                click.echo("-" * 160)
                click.echo(
                    f"{'Worker ID':<10} | {'Hostname':<15} | {'IP Address':<15} | {'Status':<8} | {'Tasks':<5} | {'CPU':<4} | {'Free CPU':<8} | {'RAM':<6} | {'Free RAM':<8} | {'VRAM':<6} | {'Free VRAM':<9} | {'Labels'}"
                )
                click.echo("-" * 160)
                for host in data:
                    if not host.get("is_active"):
                        status = "INACTIVE"
                    elif host.get("cordoned"):
                        status = "CORDONED"
                    else:
                        status = "ACTIVE"
                    worker_id = host.get("worker_id", "unknown")[:8]
                    hostname = host.get("hostname", "unknown")[:15]
                    ip = host.get("ip_address", "unknown")
                    total_cpu = host.get("cpu_cores", 0)
                    total_ram = host.get("ram_gb", 0)
                    total_vram = host.get("vram_gb", 0) or 0

                    # Look up allocations using full worker_id
                    full_wid = host.get("worker_id", "")
                    alloc = task_counts.get(
                        full_wid, {"count": 0, "cpu": 0, "ram": 0.0, "vram": 0.0}
                    )
                    task_count = alloc["count"]
                    free_cpu = total_cpu - alloc["cpu"]
                    free_ram = total_ram - alloc["ram"]
                    free_vram = total_vram - alloc["vram"]

                    ram_str = f"{total_ram:.1f}G"
                    free_ram_str = f"{free_ram:.1f}G"
                    vram_str = f"{total_vram:.1f}G" if total_vram else "-"
                    free_vram_str = f"{free_vram:.1f}G" if total_vram else "-"

                    labels = host.get("labels", {})
                    if isinstance(labels, str):
                        try:
                            labels = json.loads(labels)
                        except Exception:
                            pass
                    labels_str = (
                        ",".join([f"{k}={v}" for k, v in labels.items()])
                        if isinstance(labels, dict) and labels
                        else "none"
                    )

                    click.echo(
                        f"{worker_id:<10} | {hostname:<15} | {ip:<15} | {status:<8} | {task_count:<5} | {total_cpu:<4} | {free_cpu:<8} | {ram_str:<6} | {free_ram_str:<8} | {vram_str:<6} | {free_vram_str:<9} | {labels_str}"
                    )
                click.echo("-" * 160)
            else:
                click.echo(f"Error fetching nodes: {r.status_code}")
        except Exception as e:
            click.echo(f"Failed to connect to server: {e}")

    @node.command(name="show")
    @click.argument("node_id")
    @click.option("--server", help="Sage Server URL")
    def node_show(node_id, server):
        """Show detailed information about a node and its tasks."""
        if not server:
            server = discover_server()
            if not server:
                click.echo("Error: Could not discover Sage Server.")
                return

        try:
            # 1. Find the node
            r = requests.get(f"{server}/hosts")
            if r.status_code != 200:
                click.echo(f"Error fetching hosts: {r.status_code}")
                return

            hosts = r.json().get("data", [])
            target_host = _find_by_prefix(
                hosts, node_id, id_field="worker_id", name_field="hostname"
            )

            if not target_host:
                click.echo(f"Node '{node_id}' not found.")
                return

            # 2. Get tasks for this node
            worker_id = target_host.get("worker_id")
            r_tasks = requests.get(
                f"{server}/tasks", params={"assigned_node_id": worker_id, "limit": 20}
            )
            tasks = []
            if r_tasks.status_code == 200:
                tasks = r_tasks.json().get("data", [])

            # 3. Display Info
            click.echo("\nNode Detailed Information")
            click.echo("========================    =")

            if not target_host.get("is_active"):
                status = "INACTIVE"
            elif target_host.get("cordoned"):
                status = "CORDONED (unschedulable)"
            else:
                status = "ACTIVE"

            click.echo(f"Worker ID:    {worker_id}")
            click.echo(f"Hostname:     {target_host.get('hostname', 'unknown')}")
            click.echo(f"IP Address:   {target_host.get('ip_address')}")
            click.echo(f"Status:       {status}")
            click.echo(f"Last Seen:    {ui.to_local(target_host.get('last_checkin'))}")
            click.echo(f"Sagent Ver:   {target_host.get('sagent_version', 'unknown')}")

            click.echo("\nResources")
            click.echo("---------")
            click.echo(
                f"CPU:          {target_host.get('cpu_cores')} Cores ({target_host.get('cpu_speed_ghz', 0)} GHz)"
            )
            click.echo(f"RAM:          {target_host.get('ram_gb', 0):.1f} GB")
            click.echo(f"Storage:      {target_host.get('storage_gb', 0):.1f} GB")

            if target_host.get("gpu_class"):
                click.echo(
                    f"GPU:          {target_host.get('gpu_manufacturer')} {target_host.get('gpu_class')}"
                )
                click.echo(f"VRAM:         {target_host.get('vram_gb', 0):.1f} GB")
                # Show CUDA/ROCm version if available
                if target_host.get("cuda_version"):
                    click.echo(f"CUDA:         {target_host.get('cuda_version')}")
                elif target_host.get("rocm_version"):
                    click.echo(f"ROCm:         {target_host.get('rocm_version')}")
            else:
                click.echo("GPU:          None")

            if not tasks:
                click.echo("\nNo tasks found for this node.")
            else:
                ui.print_task_table_split(tasks, recent_title="Recent Tasks", limit=20)

        except Exception as e:
            click.echo(f"Error: {e}")

    @node.command(name="ssh")
    @click.argument("node_id")
    @click.option("--user", "-u", help="SSH user (default: current)")
    @click.option("--server", help="Sage Server URL")
    def node_ssh(node_id, user, server):
        """SSH into a compute node using its registered IP."""
        if not server:
            server = discover_server()
            if not server:
                click.echo("Error: Could not discover Sage Server.")
                return

        try:
            # Get host info
            r = requests.get(f"{server}/hosts")
            if r.status_code != 200:
                click.echo(f"Error fetching hosts: {r.status_code}")
                return

            hosts = r.json().get("data", [])
            target_host = _find_by_prefix(
                hosts, node_id, id_field="worker_id", name_field="hostname"
            )

            if not target_host:
                click.echo(f"Node '{node_id}' not found.")
                return

            ip = target_host.get("ip_address")
            if not ip:
                click.echo(f"Node '{node_id}' has no registered IP address.")
                return

            click.echo(f"Connecting to {ip}...")

            ssh_cmd = ["ssh"]
            if user:
                ssh_cmd.extend(["-l", user])
            ssh_cmd.append(ip)

            # Replace current process with ssh
            os.execvp("ssh", ssh_cmd)

        except Exception as e:
            click.echo(f"Error: {e}")

    @node.command(name="label")
    @click.argument("node_id")
    @click.argument("labels", nargs=-1, required=True)
    @click.option("--server", help="Sage Server URL")
    def node_label(node_id, labels, server):
        """Assign key-value labels to a node. Usage: sage node label <node_id> key=value [key2=value2...]"""
        if not server:
            server = discover_server()
            if not server:
                click.echo("Error: Could not discover Sage Server.")
                return

        # Parse labels
        label_dict = {}
        for label in labels:
            if "=" not in label:
                click.echo(f"Error: Invalid label format '{label}'. Use key=value")
                return
            k, v = label.split("=", 1)
            label_dict[k.strip()] = v.strip()

        try:
            # Resolve node_id first (prefix support)
            r = requests.get(f"{server}/hosts")
            if r.status_code == 200:
                hosts = r.json().get("data", [])
                target_host = None
                for h in hosts:
                    if (
                        h.get("worker_id", "").startswith(node_id)
                        or h.get("hostname", "") == node_id
                    ):
                        target_host = h
                        break
                if target_host:
                    node_id = target_host["worker_id"]
                else:
                    click.echo(f"Error: Node '{node_id}' not found.")
                    return

            url = f"{server}/hosts/{node_id}/labels"
            r = requests.post(url, json=label_dict)
            if r.status_code == 200:
                click.echo(
                    f"[OK] {r.json().get('message', 'Labels updated successfully')}"
                )
            else:
                click.echo(f"[ERROR] Failed to update labels: {r.text}")
        except Exception as e:
            click.echo(f"[ERROR] Error: {e}")

    def _resolve_node(server: str, node_id: str):
        """Resolve a node by hostname or worker_id prefix. Returns the host dict or None."""
        try:
            r = requests.get(f"{server}/hosts")
            if r.status_code != 200:
                return None
            for h in r.json().get("data", []):
                if (
                    h.get("worker_id", "").startswith(node_id)
                    or h.get("hostname", "") == node_id
                ):
                    return h
            return None
        except Exception:
            return None

    @node.command(name="cordon")
    @click.argument("node_id")
    @click.option("--server", help="Sage Server URL")
    def node_cordon(node_id, server):
        """Mark a node as unschedulable. Running tasks are unaffected.

        \b
        Cordoned nodes are skipped by the scheduler — no new tasks will be
        assigned to them. Existing tasks continue until completion.

        \b
        Examples:
            sage node cordon compute-01
            sage node cordon ea4e7d2e
        """
        if not server:
            server = discover_server()
            if not server:
                ui.error("Could not discover Sage Server.")
                return

        host = _resolve_node(server, node_id)
        if not host:
            ui.error(f"Node '{node_id}' not found.")
            return

        worker_id = host["worker_id"]
        hostname = host.get("hostname", worker_id[:12])
        try:
            r = requests.post(f"{server}/hosts/{worker_id}/cordon")
            if r.status_code == 200:
                ui.success(
                    f"Cordoned {hostname} — no new tasks will be scheduled here."
                )
            else:
                ui.error(f"Failed to cordon: {r.text}")
        except Exception as e:
            ui.error(f"Network error: {e}")

    @node.command(name="uncordon")
    @click.argument("node_id")
    @click.option("--server", help="Sage Server URL")
    def node_uncordon(node_id, server):
        """Restore a cordoned node to schedulable state.

        \b
        Examples:
            sage node uncordon compute-01
            sage node uncordon ea4e7d2e
        """
        if not server:
            server = discover_server()
            if not server:
                ui.error("Could not discover Sage Server.")
                return

        host = _resolve_node(server, node_id)
        if not host:
            ui.error(f"Node '{node_id}' not found.")
            return

        worker_id = host["worker_id"]
        hostname = host.get("hostname", worker_id[:12])
        try:
            r = requests.post(f"{server}/hosts/{worker_id}/uncordon")
            if r.status_code == 200:
                ui.success(f"Uncordoned {hostname} — scheduler can assign tasks again.")
            else:
                ui.error(f"Failed to uncordon: {r.text}")
        except Exception as e:
            ui.error(f"Network error: {e}")

    @node.command(name="clear")
    @click.argument("node_id")
    @click.option("--server", help="Sage Server URL")
    @click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt")
    def node_clear(node_id, server, yes):
        """Cancel all active tasks on a node."""
        if not server:
            server = discover_server()
            if not server:
                click.echo("Error: Could not discover Sage Server.")
                return

        try:
            # Resolve node_id (prefix/hostname support)
            r = requests.get(f"{server}/hosts")
            if r.status_code != 200:
                click.echo(f"Error: Could not fetch nodes from server: {r.status_code}")
                return

            hosts = r.json().get("data", [])
            target_host = _find_by_prefix(
                hosts, node_id, id_field="worker_id", name_field="hostname"
            )
            if not target_host:
                click.echo(f"Error: Node '{node_id}' not found.")
                return

            worker_id = target_host["worker_id"]
            hostname = target_host.get("hostname", "Unknown")

            # Fetch active tasks on this node
            r_tasks = requests.get(
                f"{server}/tasks",
                params={"assigned_node_id": worker_id, "limit": 1000},
            )
            if r_tasks.status_code != 200:
                click.echo(f"Error: Could not fetch tasks: {r_tasks.status_code}")
                return

            tasks = r_tasks.json().get("data", [])
            active_tasks = [
                t
                for t in tasks
                if t.get("status")
                in ("CREATED", "STARTED", "RUNNING", "WAITING", "QUEUED")
            ]

            if not active_tasks:
                click.echo(f"No active tasks on node '{hostname}'.")
                return

            if not yes:
                click.echo(
                    f"This will cancel {len(active_tasks)} task(s) on node '{hostname}':"
                )
                for t in active_tasks:
                    tid = t.get("task_id", "")[:8]
                    job = t.get("job_name", "unknown")
                    status = t.get("status", "UNKNOWN")
                    click.echo(f"  {tid}  {status:<10} {job}")
                if not click.confirm("Proceed?"):
                    click.echo("Aborted.")
                    return

            cancelled = 0
            for t in active_tasks:
                task_id = t["task_id"]
                r_cancel = requests.post(f"{server}/tasks/{task_id}/cancel")
                if r_cancel.status_code == 200:
                    cancelled += 1
                else:
                    click.echo(
                        f"  [WARN] Failed to cancel {task_id[:8]}: {r_cancel.text}"
                    )

            click.echo(
                f"[OK] Cancelled {cancelled}/{len(active_tasks)} tasks on '{hostname}'."
            )

        except Exception as e:
            click.echo(f"[ERROR] Error: {e}")

    @node.command(name="deactivate")
    @click.argument("node_id")
    @click.option("--server", help="Sage Server URL")
    @click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt")
    def node_deactivate(node_id, server, yes):
        """Permanently delete a node from the Sage Server database."""
        if not server:
            server = discover_server()
            if not server:
                click.echo("Error: Could not discover Sage Server.")
                return

        try:
            # Resolve node_id first (prefix support)
            r = requests.get(f"{server}/hosts")
            if r.status_code == 200:
                hosts = r.json().get("data", [])
                target_host = None
                for h in hosts:
                    if (
                        h.get("worker_id", "").startswith(node_id)
                        or h.get("hostname", "") == node_id
                    ):
                        target_host = h
                        break
                if target_host:
                    node_id = target_host["worker_id"]
                    hostname = target_host.get("hostname", "Unknown")
                else:
                    click.echo(f"Error: Node '{node_id}' not found.")
                    return
            else:
                click.echo(f"Error: Could not fetch nodes from server: {r.status_code}")
                return

            if not yes:
                if not click.confirm(
                    f"Are you sure you want to deactivate and DELETE node '{hostname}' ({node_id})?"
                ):
                    click.echo("Aborted.")
                    return

            url = f"{server}/hosts/{node_id}"
            r = requests.delete(url)
            if r.status_code == 200:
                click.echo(
                    f"[OK] {r.json().get('message', 'Node deleted successfully')}"
                )
            else:
                click.echo(f"[ERROR] Failed to delete node: {r.text}")
        except Exception as e:
            click.echo(f"[ERROR] Error: {e}")

    @node.command(name="reboot")
    @click.argument("node_id")
    @click.option("--server", help="Sage Server URL")
    @click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt")
    def node_reboot(node_id, server, yes):
        """Request a remote reboot of a compute node via sagent."""
        if not server:
            server = discover_server()
            if not server:
                ui.error("Could not discover Sage Server.")
                return

        try:
            # Resolve node_id (prefix/hostname support)
            r = requests.get(f"{server}/hosts")
            if r.status_code != 200:
                ui.error(f"Could not fetch nodes: {r.status_code}")
                return

            hosts = r.json().get("data", [])
            target = _find_by_prefix(
                hosts, node_id, id_field="worker_id", name_field="hostname"
            )
            if not target:
                ui.error(f"Node '{node_id}' not found.")
                return

            worker_id = target["worker_id"]
            hostname = target.get("hostname", "unknown")

            if not yes:
                if not click.confirm(
                    f"Reboot node '{hostname}' ({worker_id[:8]})? "
                    "Active tasks will be stopped."
                ):
                    click.echo("Aborted.")
                    return

            r = requests.post(f"{server}/hosts/{worker_id}/reboot")
            if r.status_code == 200:
                ui.success(
                    f"Reboot requested for '{hostname}'. "
                    "It will reboot on next check-in."
                )
            else:
                ui.error(f"Failed: {r.text}")
        except Exception as e:
            ui.error(f"Error: {e}")

    @node.command(name="update")
    @click.argument("node_id")
    @click.option("--user", "-u", default="root", help="SSH user (default: root)")
    @click.option("--server", help="Sage Server URL")
    @click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt")
    def node_update(node_id, user, server, yes):
        """Upgrade a compute node's OS to Ubuntu 26.04 LTS.

        Copies the bundled upgrade script to the node, launches it inside a
        detached tmux session, and attaches your terminal to it. If your SSH
        drops mid-upgrade, re-run `sage node update` (or `sage node ssh` then
        `tmux attach -t sage-upgrade`) to reattach.
        """
        if not server:
            server = discover_server()
            if not server:
                ui.error("Could not discover Sage Server.")
                return

        try:
            r = requests.get(f"{server}/hosts")
            if r.status_code != 200:
                ui.error(f"Could not fetch nodes: {r.status_code}")
                return

            hosts = r.json().get("data", [])
            target = _find_by_prefix(
                hosts, node_id, id_field="worker_id", name_field="hostname"
            )
            if not target:
                ui.error(f"Node '{node_id}' not found.")
                return

            ip = target.get("ip_address")
            if not ip:
                ui.error(f"Node '{node_id}' has no registered IP address.")
                return

            hostname = target.get("hostname", "unknown")
            worker_id = target["worker_id"]

            if not yes:
                if not click.confirm(
                    f"Upgrade node '{hostname}' ({worker_id[:8]}, {ip}) to "
                    "Ubuntu 26.04? Sagent will be stopped, and the node will "
                    "reboot at the end."
                ):
                    click.echo("Aborted.")
                    return

            script_path = Path(__file__).parent / "scripts" / "upgrade_node_to_2604.sh"
            if not script_path.exists():
                ui.error(f"Bundled upgrade script not found at {script_path}")
                return

            remote_path = "/tmp/sage_node_upgrade.sh"
            target_spec = f"{user}@{ip}"

            click.echo(f"Copying upgrade script to {target_spec}:{remote_path} ...")
            rc = subprocess.call(
                ["scp", str(script_path), f"{target_spec}:{remote_path}"]
            )
            if rc != 0:
                ui.error(f"scp failed (exit {rc})")
                return

            click.echo(
                "Launching upgrade in tmux session 'sage-upgrade'. "
                "Detach with Ctrl-b d; reattach with `sage node update` "
                "or `tmux attach -t sage-upgrade`."
            )
            # tmux new-session -A: attach if exists, else create. The script's
            # SAGE_UPGRADE_FORCE=1 guard is set since we're launching it
            # ourselves under tmux already.
            remote_cmd = (
                f"chmod +x {remote_path} && "
                f"sudo tmux new-session -A -s sage-upgrade "
                f'"bash {remote_path}; echo; '
                f"echo 'Upgrade finished — press Enter to close session'; read\""
            )
            os.execvp("ssh", ["ssh", "-t", target_spec, remote_cmd])

        except Exception as e:
            ui.error(f"Error: {e}")
