"""
Sage CLI UI utilities.

Provides colorized output, progress bars, and formatted displays.
"""

import json as json_module
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

# Use click's styling (built-in, no extra dependencies)
import click


def resolve_node_name(
    node_id: Optional[str], node_map: Optional[Dict[str, str]] = None
) -> str:
    """Resolve a worker_id to hostname using a pre-built map.

    Returns hostname if found, otherwise truncated UUID, or '-'.
    """
    if not node_id:
        return "-"
    if node_map and node_id in node_map:
        return node_map[node_id]
    return node_id[:12]


def build_node_map(hosts: List[Dict[str, Any]]) -> Dict[str, str]:
    """Build a worker_id -> hostname lookup from hosts list."""
    return {h["worker_id"]: h.get("hostname", h["worker_id"][:12]) for h in hosts}


def to_local(ts: Any) -> str:
    """Convert a UTC timestamp string to local time display string.

    Accepts ISO format strings (from server) or datetime objects.
    Returns formatted local time string like '04/07 10:30'.
    """
    if ts is None:
        return "-"
    try:
        if isinstance(ts, str):
            dt = datetime.fromisoformat(ts)
        elif isinstance(ts, datetime):
            dt = ts
        else:
            return str(ts)

        # Server timestamps are naive UTC — attach timezone then convert
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local_dt = dt.astimezone()
        return local_dt.strftime("%m/%d %H:%M")
    except Exception:
        return str(ts)[:16] if ts else "-"


# Status colors
STATUS_COLORS = {
    "CREATED": "cyan",
    "QUEUED": "cyan",
    "WAITING": "magenta",
    "STARTED": "yellow",
    "RUNNING": "yellow",
    "SUSPENDED": "blue",
    "COMPLETED": "green",
    "FAILED": "red",
    "CANCELLED": "magenta",
    "RETRY": "yellow",
}

# Failure reason severity colors
FAILURE_COLORS = {
    "oom": "red",
    "timeout": "yellow",
    "heartbeat": "yellow",
    "sigkill": "red",
    "sigsegv": "red",
    "sigterm": "yellow",
}


def style_status(status: str) -> str:
    """Return colorized status string."""
    color = STATUS_COLORS.get((status or "UNKNOWN").strip().upper(), "white")
    status = status or "UNKNOWN"
    return click.style(status, fg=color, bold=True)


def format_readiness(task: Dict[str, Any]) -> str:
    """Return a compact readiness indicator for a task.

    Returns:
        - '●' (green) if ready
        - '○' (yellow) if health_endpoint is set but not yet ready
        - '' (empty) if the task doesn't declare a health_endpoint
    """
    if not task.get("health_endpoint"):
        return ""
    ready = task.get("ready")
    if ready is True:
        return click.style("●", fg="green", bold=True)
    if ready is False:
        return click.style("○", fg="red", bold=True)
    return click.style("○", fg="yellow", bold=True)


def format_ports(ports_raw: Any) -> str:
    """Format a ports field (JSON string or list) into a compact display string."""
    if not ports_raw:
        return ""
    import json as _json

    try:
        port_list = _json.loads(ports_raw) if isinstance(ports_raw, str) else ports_raw
        if not port_list:
            return ""
        parts = []
        for p in port_list:
            if isinstance(p, dict):
                hp = p.get("host", "")
                proto = p.get("protocol", "")
                label = str(hp)
                if proto:
                    label += f"/{proto}"
                parts.append(label)
            else:
                parts.append(str(p))
        return ", ".join(parts)
    except Exception:
        return ""


def success(message: str) -> None:
    """Print success message in green."""
    click.echo(click.style("[OK] ", fg="green", bold=True) + message)


def error(message: str) -> None:
    """Print error message in red."""
    click.echo(click.style("[ERROR] ", fg="red", bold=True) + message, err=True)


def warning(message: str) -> None:
    """Print warning message in yellow."""
    click.echo(click.style("[WARN] ", fg="yellow", bold=True) + message)


def info(message: str) -> None:
    """Print info message in cyan."""
    click.echo(click.style("[INFO] ", fg="cyan") + message)


def header(title: str) -> None:
    """Print a section header."""
    click.echo()
    click.echo(click.style(f"=== {title} ===", fg="blue", bold=True))


def dim(message: str) -> str:
    """Return dimmed text."""
    return click.style(message, dim=True)


def bold(message: str) -> str:
    """Return bold text."""
    return click.style(message, bold=True)


def cyan(message: str) -> str:
    """Return cyan text."""
    return click.style(message, fg="cyan")


def green(message: str) -> str:
    """Return green text."""
    return click.style(message, fg="green")


def red(message: str) -> str:
    """Return red text."""
    return click.style(message, fg="red")


def yellow(message: str) -> str:
    """Return yellow text."""
    return click.style(message, fg="yellow")


def blue(message: str) -> str:
    """Return blue text."""
    return click.style(message, fg="blue")


def magenta(message: str) -> str:
    """Return magenta text."""
    return click.style(message, fg="magenta")


def format_duration(start, end=None) -> str:
    """Format duration between two timestamps as human-readable string.

    Args:
        start: Start datetime or ISO string
        end: End datetime or ISO string. If None, uses now.

    Returns:
        Formatted duration string like '2h 15m' or '45s'
    """
    if start is None:
        return "-"

    if isinstance(start, str):
        try:
            start = datetime.fromisoformat(start)
        except (ValueError, TypeError):
            return "-"

    if end is None:
        # Use UTC if start looks like a UTC timestamp (naive datetime from server),
        # otherwise use local time.  Server stores naive UTC via datetime.now() in
        # containers, so we match it here to avoid negative elapsed times.
        from datetime import timezone

        end = datetime.now(timezone.utc).replace(tzinfo=None)
    elif isinstance(end, str):
        try:
            end = datetime.fromisoformat(end)
        except (ValueError, TypeError):
            end = datetime.now()

    delta = end - start
    total_seconds = int(delta.total_seconds())

    if total_seconds < 0:
        return "-"
    elif total_seconds < 60:
        return f"{total_seconds}s"
    elif total_seconds < 3600:
        minutes = total_seconds // 60
        seconds = total_seconds % 60
        return f"{minutes}m {seconds}s"
    else:
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        return f"{hours}h {minutes}m"


def format_failure_reason(reason: Optional[str]) -> str:
    """Format a failure reason with semantic coloring.

    Args:
        reason: Failure reason string (e.g. 'OOM killed', 'Heartbeat timeout')

    Returns:
        Colorized failure reason string, or empty string if None
    """
    if not reason:
        return ""

    reason_lower = reason.lower()
    color = "red"  # default
    for keyword, c in FAILURE_COLORS.items():
        if keyword in reason_lower:
            color = c
            break

    return click.style(reason, fg=color)


def format_task_row(task: Dict[str, Any]) -> str:
    """Format a task as a single-line row."""
    task_id = (task.get("task_id") or "unknown")[:8]
    # Show tree indicator for child tasks (fixed 4-column prefix)
    if task.get("parent_task_id"):
        prefix = " └  "
    elif task.get("master_key"):
        prefix = " ★  "
    else:
        prefix = "    "
    project = (task.get("project_name") or "unknown")[:20]
    job = (task.get("job_name") or "unknown")[:15]

    # Progress indicator if available
    progress = task.get("progress")
    progress_str = f" [{progress}%]" if progress is not None else ""

    # Duration
    started_at = task.get("started_at")
    updated_at = task.get("updated_at")
    task_status = task.get("status", "")
    if started_at and task_status in ("COMPLETED", "FAILED", "CANCELLED"):
        duration = format_duration(started_at, updated_at)
    elif started_at:
        duration = format_duration(started_at)
    else:
        duration = "-"

    # Failure reason (truncated)
    failure = task.get("failure_reason", "")
    failure_str = f" {format_failure_reason(failure[:30])}" if failure else ""

    # Created at timestamp (converted to local time)
    created_str = to_local(task.get("created_at"))

    # Ports column
    ports_display = format_ports(task.get("ports"))
    ports_raw = ports_display[:14] if ports_display else "-"

    # Readiness glyph — appears right after Status. Single char + trailing
    # space so it takes 2 columns of visible width, consistent whether
    # present or not.
    readiness_glyph = format_readiness(task)
    readiness_col = f"{readiness_glyph} " if readiness_glyph else "  "

    # Pad plain strings before applying ANSI colors so column widths are correct
    id_col = dim(f"{task_id:<10}")
    status_raw = task.get("status", "UNKNOWN")
    status_col = style_status(f"{status_raw:<12}")
    project_col = f"{project:<20}"
    job_col = f"{job:<15}"
    created_col = f"{created_str:<14}"
    duration_col = f"{duration:<8}"
    ports_col = (
        click.style(f"{ports_raw:<15}", fg="blue")
        if ports_display
        else dim(f"{ports_raw:<15}")
    )

    # Completion status from task (truncated)
    comp_status = task.get("completion_status", "")
    comp_str = f" {dim(comp_status[:30])}" if comp_status else ""

    return f"{prefix}{id_col}{status_col} {readiness_col}{project_col} {job_col} {created_col} {duration_col} {ports_col}{progress_str}{failure_str}{comp_str}"


ACTIVE_STATUSES = {
    "CREATED",
    "QUEUED",
    "WAITING",
    "STARTED",
    "RUNNING",
    "SUSPENDED",
    "RETRY",
}


def _group_parent_child(tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Reorder tasks so children appear directly after their parent."""
    by_id = {t.get("task_id"): t for t in tasks}
    children_of: Dict[str, List[Dict[str, Any]]] = {}
    roots = []
    for t in tasks:
        parent = t.get("parent_task_id")
        if parent and parent in by_id:
            children_of.setdefault(parent, []).append(t)
        else:
            roots.append(t)
    result = []
    for t in roots:
        result.append(t)
        for child in children_of.get(t.get("task_id", ""), []):
            result.append(child)
    return result


def print_task_table(tasks: List[Dict[str, Any]], title: str = "Tasks") -> None:
    """Print tasks in a formatted table."""
    if not tasks:
        info("No tasks found.")
        return

    header(title)
    # Pad raw strings first, then apply ANSI styling — otherwise :<N counts the
    # invisible ANSI bytes and the column goes unpadded. Spacing here mirrors
    # format_task_row exactly (no gap between ID and Status).
    id_hdr = dim(f"{'ID':<10}")
    # "  " is the 2-col readiness slot (●/○ + space) — blank in the header.
    click.echo(
        f"    {id_hdr}{'Status':<12}   {'Project':<20} {'Job':<15} {'Created':<14} {'Duration':<8} {'Ports':<15}"
    )
    click.echo(dim("-" * 112))

    for task in _group_parent_child(tasks):
        click.echo(format_task_row(task))

    click.echo()


def print_task_table_split(
    tasks: List[Dict[str, Any]],
    recent_title: str = "Recent Tasks",
    limit: int = 10,
) -> None:
    """Print tasks split into Active and Recent sections.

    Active tasks (CREATED, QUEUED, WAITING, STARTED, RUNNING, SUSPENDED, RETRY)
    are shown first, followed by the most recent completed/failed/cancelled tasks.
    """
    if not tasks:
        info("No tasks found.")
        return

    # Collect IDs of master tasks that have active children
    active_parent_ids = set()
    for t in tasks:
        if t.get("parent_task_id") and t.get("status", "").upper() in ACTIVE_STATUSES:
            active_parent_ids.add(t["parent_task_id"])

    active = [
        t
        for t in tasks
        if t.get("status", "").upper() in ACTIVE_STATUSES
        or t.get("task_id") in active_parent_ids
    ]
    recent = [t for t in tasks if t not in active]

    if active:
        print_task_table(active, title=f"Active Tasks ({len(active)})")

    recent = recent[:limit]
    if recent:
        print_task_table(recent, title=recent_title)
    elif not active:
        info("No tasks found.")


def print_node_table(
    nodes: List[Dict[str, Any]],
    title: str = "Nodes",
    task_counts: Optional[Dict[str, Dict[str, Any]]] = None,
) -> None:
    """Print nodes in a formatted table.

    Args:
        nodes: List of node dicts from the server.
        title: Table title.
        task_counts: Optional dict mapping worker_id to allocation info
                     (keys: count, cpu, ram, vram).
    """
    if not nodes:
        info("No nodes found.")
        return

    if task_counts is None:
        task_counts = {}

    header(title)
    click.echo(
        f"{'ID':<12} {'Hostname':<15} {'CPU':<6} {'Free CPU':<9} {'RAM':<8} {'Free RAM':<9} {'VRAM':<8} {'Free VRAM':<10} {'Tasks':<6} {'Status':<10}"
    )
    click.echo(dim("-" * 100))

    for node in nodes:
        node_id = (node.get("worker_id") or "unknown")[:8]
        hostname = (node.get("hostname") or "unknown")[:13]
        total_cpu = node.get("cpu_cores", 0)
        total_ram = node.get("ram_gb", 0)
        total_vram = node.get("vram_gb", 0) or 0

        full_wid = node.get("worker_id", "")
        alloc = task_counts.get(
            full_wid, {"count": 0, "cpu": 0, "ram": 0.0, "vram": 0.0}
        )
        free_cpu = total_cpu - alloc["cpu"]
        free_ram = total_ram - alloc["ram"]
        free_vram = total_vram - alloc["vram"]

        cpu_str = str(total_cpu)
        free_cpu_str = str(free_cpu)
        ram_str = f"{total_ram:.1f}G"
        free_ram_str = f"{free_ram:.1f}G"
        vram_str = f"{total_vram:.1f}G" if total_vram else "-"
        free_vram_str = f"{free_vram:.1f}G" if total_vram else "-"
        tasks_str = str(alloc["count"])

        is_active = node.get("is_active", False)
        status = (
            click.style("UP", fg="green", bold=True)
            if is_active
            else click.style("DOWN", fg="red")
        )

        click.echo(
            f"{dim(node_id):<12} {hostname:<15} {cpu_str:<6} {free_cpu_str:<9} {ram_str:<8} {free_ram_str:<9} {vram_str:<8} {free_vram_str:<10} {tasks_str:<6} {status}"
        )

    click.echo()


def print_job_detail(task: Dict[str, Any]) -> None:
    """Print detailed view of a single job/task."""
    header(f"Job: {task.get('job_name', 'unknown')}")

    fields = [
        ("Task ID", task.get("task_id", "unknown")),
        ("Project", task.get("project_name", "-")),
        ("Status", style_status(task.get("status", "UNKNOWN"))),
        ("Type", task.get("type", "JOB")),
        ("Node", task.get("_node_hostname") or task.get("assigned_node_id") or "-"),
        ("Priority", str(task.get("priority", 0))),
    ]

    # Timing (converted to local time)
    created = task.get("created_at")
    started = task.get("started_at")
    updated = task.get("updated_at")
    if created:
        fields.append(("Created", to_local(created)))
    if started:
        fields.append(("Started", to_local(started)))

    task_status = task.get("status", "")
    if started and task_status in ("COMPLETED", "FAILED", "CANCELLED"):
        fields.append(("Duration", format_duration(started, updated)))
    elif started:
        fields.append(("Elapsed", format_duration(started)))

    # Exit info
    exit_code = task.get("exit_code")
    if exit_code is not None:
        fields.append(("Exit Code", str(exit_code)))

    failure = task.get("failure_reason")
    if failure:
        fields.append(("Failure", format_failure_reason(failure)))

    # Progress
    progress = task.get("progress")
    if progress is not None:
        bar_width = 20
        filled = int(bar_width * progress / 100)
        bar = click.style("#" * filled, fg="cyan") + click.style(
            "-" * (bar_width - filled), dim=True
        )
        fields.append(("Progress", f"[{bar}] {progress}%"))

    progress_msg = task.get("progress_message")
    if progress_msg:
        fields.append(("", progress_msg))

    comp_status = task.get("completion_status")
    if comp_status:
        fields.append(("Status", comp_status))

    # Ports
    ports_str = format_ports(task.get("ports"))
    if ports_str:
        fields.append(("Ports", ports_str))

    # Health endpoint + readiness
    health_endpoint = task.get("health_endpoint")
    if health_endpoint:
        fields.append(("Health Endpoint", health_endpoint))
        ready = task.get("ready")
        if ready is True:
            ready_str = click.style("● ready", fg="green", bold=True)
        elif ready is False:
            ready_str = click.style("○ unhealthy", fg="red", bold=True)
        else:
            ready_str = click.style("○ starting", fg="yellow", bold=True)
        fields.append(("Readiness", ready_str))

    # Resources
    cpu = task.get("required_cpu_cores")
    ram = task.get("required_ram_gb")
    gpu = task.get("required_gpu_type")
    vram = task.get("required_vram_gb")
    if cpu or ram:
        res = f"{cpu} cores, {ram}G RAM"
        if gpu:
            res += f", {gpu} GPU"
        if vram:
            res += f" ({vram}G VRAM)"
        fields.append(("Resources", res))

    # Metrics summary (resource usage from completed tasks)
    metrics_raw = task.get("metrics_summary")
    if metrics_raw:
        import json as _json

        try:
            ms = (
                _json.loads(metrics_raw)
                if isinstance(metrics_raw, str)
                else metrics_raw
            )
            cpu_info = (
                f"avg {ms.get('cpu_avg', 0):.0f}% / peak {ms.get('cpu_peak', 0):.0f}%"
            )
            fields.append(("CPU Usage", cpu_info))

            mem_peak = ms.get("mem_peak_mb", 0)
            mem_limit = ms.get("mem_limit_mb", 0)
            mem_info = f"peak {mem_peak:.0f}MB"
            if mem_limit:
                pct = (mem_peak / mem_limit) * 100 if mem_limit else 0
                mem_info += f" / {mem_limit:.0f}MB ({pct:.0f}%)"
            fields.append(("RAM Usage", mem_info))

            gpu_peak = ms.get("gpu_mem_peak_mb")
            if gpu_peak:
                gpu_info = f"peak {gpu_peak:.0f}MB VRAM"
                gpu_util = ms.get("gpu_util_peak")
                if gpu_util:
                    gpu_info += f", {gpu_util:.0f}% util"
                fields.append(("GPU Usage", gpu_info))
        except Exception:
            pass

    # Master/child relationship
    parent_id = task.get("parent_task_id")
    has_master_key = bool(task.get("master_key"))
    if parent_id:
        parent_label = dim(parent_id[:8])
        parent_name = task.get("_parent_name")
        if parent_name:
            parent_label += f" ({parent_name})"
        fields.append(("Parent Task", parent_label))
    if has_master_key:
        fields.append(("Role", click.style("MASTER", fg="magenta", bold=True)))

    # Print
    max_label = max(len(f[0]) for f in fields if f[0])
    for label, value in fields:
        if label:
            click.echo(f"  {dim(label + ':'):<{max_label + 4}} {value}")
        else:
            click.echo(f"  {'':>{max_label + 4}} {value}")

    # Print child tasks if provided
    children = task.get("_children", [])
    if children:
        click.echo()
        click.echo(f"  {click.style(f'Child Tasks ({len(children)})', bold=True)}")
        click.echo(f"  {dim('ID'):<12} {'Status':<12} {'Job':<20} {'Duration':<10}")
        click.echo(f"  {dim('-' * 54)}")
        for child in children:
            cid = dim((child.get("task_id") or "?")[:8])
            cstatus = style_status(child.get("status", "?"))
            cjob = (child.get("job_name") or "?")[:20]
            cstarted = child.get("started_at")
            cupdated = child.get("updated_at")
            child_status_str = child.get("status", "")
            if cstarted and child_status_str in ("COMPLETED", "FAILED", "CANCELLED"):
                cdur = format_duration(cstarted, cupdated)
            elif cstarted:
                cdur = format_duration(cstarted)
            else:
                cdur = "-"
            click.echo(f"  {cid}  {cstatus:<20} {cjob:<20} {cdur}")

    click.echo()


def print_schedule_table(
    schedules: List[Dict[str, Any]], title: str = "Schedules"
) -> None:
    """Print schedules in a formatted table."""
    if not schedules:
        info("No schedules found.")
        return

    header(title)
    click.echo(
        f"{dim('ID'):<10} {'Name':<20} {'Expression':<18} {'Active':<8} {'Runs':<8} {'Next Run':<22}"
    )
    click.echo(dim("-" * 90))

    for s in schedules:
        sid = (s.get("schedule_id") or "unknown")[:8]
        name = (s.get("name") or "unknown")[:18]
        expr = (s.get("cron_expression") or "")[:16]
        active = s.get("is_active", False)
        active_str = (
            click.style("YES", fg="green", bold=True)
            if active
            else click.style("NO", fg="red")
        )
        run_count = s.get("run_count", 0)
        max_runs = s.get("max_runs")
        runs_str = f"{run_count}" if max_runs is None else f"{run_count}/{max_runs}"

        next_run = to_local(s.get("next_run_at"))

        click.echo(
            f"{dim(sid):<10} {name:<20} {expr:<18} {active_str:<8} {runs_str:<8} {next_run:<22}"
        )

    click.echo()


def print_schedule_detail(schedule: Dict[str, Any]) -> None:
    """Print detailed view of a single schedule."""
    header(f"Schedule: {schedule.get('name', 'unknown')}")

    fields = [
        ("Schedule ID", schedule.get("schedule_id", "unknown")),
        ("Name", schedule.get("name", "-")),
        ("Project", schedule.get("project_name", "-")),
        ("Expression", schedule.get("cron_expression", "-")),
        (
            "Active",
            (
                click.style("YES", fg="green", bold=True)
                if schedule.get("is_active")
                else click.style("NO", fg="red")
            ),
        ),
    ]

    run_count = schedule.get("run_count", 0)
    max_runs = schedule.get("max_runs")
    runs_str = f"{run_count}" if max_runs is None else f"{run_count}/{max_runs}"
    fields.append(("Runs", runs_str))

    for key, label in [
        ("last_run_at", "Last Run"),
        ("next_run_at", "Next Run"),
        ("created_at", "Created"),
        ("updated_at", "Updated"),
    ]:
        val = schedule.get(key)
        if val:
            fields.append((label, to_local(val)))

    # Job template summary
    template = schedule.get("job_template", {})
    if template:
        job_name = template.get("job_name", "-")
        project = template.get("project_name", "-")
        fields.append(("Template Job", job_name))
        if project != "-":
            fields.append(("Template Project", project))

    max_label = max(len(f[0]) for f in fields if f[0])
    for label, value in fields:
        if label:
            click.echo(f"  {dim(label + ':'):<{max_label + 4}} {value}")

    click.echo()


def format_json(data: Any) -> str:
    """Format data as pretty-printed JSON for --json output mode."""
    return json_module.dumps(data, indent=2, default=str)


def spinner_context(message: str):
    """
    Context manager for a simple spinner.
    Falls back to simple message if no TTY.
    """

    class SimpleSpinner:
        def __enter__(self):
            if sys.stdout.isatty():
                click.echo(f"  {message}...", nl=False)
            else:
                click.echo(f"{message}...")
            return self

        def __exit__(self, *args):
            if sys.stdout.isatty():
                click.echo("\r" + " " * (len(message) + 10) + "\r", nl=False)

    return SimpleSpinner()


def progress_bar(iterable=None, length=None, label="Processing", **kwargs):
    """
    Wrapper around click.progressbar with nice defaults.
    """
    return click.progressbar(
        iterable,
        length=length,
        label=label,
        show_eta=True,
        show_percent=True,
        fill_char=click.style("#", fg="cyan"),
        empty_char="-",
        **kwargs,
    )
