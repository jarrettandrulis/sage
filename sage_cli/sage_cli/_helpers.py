"""Helpers shared across sage_cli command modules.

Anything here must be importable without triggering sage_cli.main side
effects, so the commands/ subpackage can pull it in without a circular
import.
"""

from typing import List, Optional

import click


def _find_by_prefix(
    items: list,
    prefix: str,
    id_field: str = "task_id",
    name_field: Optional[str] = None,
) -> Optional[dict]:
    """Find a single item by ID prefix or exact name match.

    Raises ClickException if `prefix` is ambiguous across the supplied list.
    """
    matches: List[dict] = []
    for item in items:
        val = item.get(id_field, "")
        if val.startswith(prefix):
            matches.append(item)
        elif name_field and item.get(name_field) == prefix:
            matches.append(item)

    if not matches:
        return None
    if len(matches) > 1:
        exact = [m for m in matches if m.get(id_field) == prefix]
        if len(exact) == 1:
            return exact[0]
        ids = [m.get(id_field, "")[:8] for m in matches]
        raise click.ClickException(
            f"Ambiguous ID '{prefix}': matches multiple items ({', '.join(ids)})"
        )
    return matches[0]
