"""
Cron expression parser and next-run calculator for Sage scheduled tasks.

Supports:
- Simple intervals: "every 5m", "every 1h", "every 24h", "every 7d"
- Standard 5-field cron: "*/5 * * * *", "0 9 * * 1-5"
"""

import re
from datetime import datetime, timedelta
from typing import Optional

# Pattern for "every Xu" format
_INTERVAL_RE = re.compile(r"^every\s+(\d+)\s*([smhd])$", re.IGNORECASE)

# Unit multipliers in seconds
_UNITS = {
    "s": 1,
    "m": 60,
    "h": 3600,
    "d": 86400,
}


def parse_interval(expr: str) -> Optional[timedelta]:
    """Parse a simple interval expression like 'every 5m' into a timedelta.

    Returns None if the expression is not a simple interval.
    """
    match = _INTERVAL_RE.match(expr.strip())
    if not match:
        return None
    amount = int(match.group(1))
    unit = match.group(2).lower()
    return timedelta(seconds=amount * _UNITS[unit])


def is_simple_interval(expr: str) -> bool:
    """Check if expression is a simple interval (every Xu)."""
    return _INTERVAL_RE.match(expr.strip()) is not None


def compute_next_run(expr: str, from_time: Optional[datetime] = None) -> datetime:
    """Compute the next run time for a cron/interval expression.

    Args:
        expr: Cron expression or simple interval (e.g. "every 5m", "*/5 * * * *")
        from_time: Base time to compute from. Defaults to now.

    Returns:
        Next run datetime.

    Raises:
        ValueError: If the expression cannot be parsed.
    """
    if from_time is None:
        from_time = datetime.now()

    # Try simple interval first
    delta = parse_interval(expr)
    if delta is not None:
        return from_time + delta

    # Try standard cron via croniter
    try:
        from croniter import croniter
    except ImportError:
        raise ImportError(
            "croniter is required for standard cron expressions. "
            "Install with: pip install croniter"
        )

    try:
        cron = croniter(expr.strip(), from_time)
        return cron.get_next(datetime)
    except (ValueError, KeyError) as e:
        raise ValueError(f"Invalid cron expression '{expr}': {e}")


def validate_expression(expr: str) -> bool:
    """Validate a cron or interval expression.

    Returns True if valid, raises ValueError if not.
    """
    if is_simple_interval(expr):
        return True

    try:
        from croniter import croniter

        croniter(expr.strip())
        return True
    except ImportError:
        raise ImportError("croniter is required for standard cron expressions.")
    except (ValueError, KeyError) as e:
        raise ValueError(f"Invalid cron expression '{expr}': {e}")
