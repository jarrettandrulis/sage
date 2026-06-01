"""Click command groups extracted from sage_cli/main.py.

Each module here exposes a `register(cli)` that attaches its group(s) to
the top-level `cli` group. main.py imports and calls each register() at
import time so the CLI surface is unchanged for end users.
"""

from sage_cli.commands import artifact, hub, job, llm, node, self_, workflow

__all__ = ["artifact", "hub", "job", "llm", "node", "self_", "workflow"]


def register_all(cli) -> None:
    """Attach every extracted group to `cli`."""
    workflow.register(cli)
    hub.register(cli)
    self_.register(cli)
    llm.register(cli)
    node.register(cli)
    artifact.register(cli)
    job.register(cli)
