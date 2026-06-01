"""In-memory heartbeat buffer with a periodic background flush.

Each pure `{"heartbeat": true}` POST from sagent used to do a fetchrow +
UPDATE inside the request handler. At N nodes × M tasks each, that's a
sustained per-second write load on the same `tasks` rows the scheduler
contends for. This buffer trades a small amount of staleness (≤ N seconds)
for a single batched UPDATE per flush.

Loss budget: the reaper threshold is 15 minutes (sage_server.main), so a
flush_interval of a few seconds plus a graceful flush on shutdown puts
us well inside the safety margin.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sage_server.db.backend import DatabaseBackend

logger = logging.getLogger(__name__)


class HeartbeatBuffer:
    """Collects task_ids whose heartbeats need touching, flushed periodically."""

    def __init__(self, database: "DatabaseBackend", flush_interval: float = 5.0):
        self._database = database
        self._flush_interval = flush_interval
        self._pending: set[str] = set()
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._running = False

    def record(self, task_id: str) -> None:
        """Mark a task as having heartbeat'd. Cheap; the flusher does the IO."""
        # Set ops are atomic in CPython, so no lock needed for record().
        self._pending.add(task_id)

    async def start(self) -> None:
        if self._task is not None:
            return
        self._running = True
        self._task = asyncio.create_task(self._run())
        logger.info("HeartbeatBuffer started (flush every %.1fs)", self._flush_interval)

    async def stop(self) -> None:
        """Cancel the flush loop and drain any remaining heartbeats."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        # One last flush so the final batch doesn't disappear on shutdown.
        await self._flush_once()
        logger.info("HeartbeatBuffer stopped")

    async def _run(self) -> None:
        while self._running:
            try:
                await asyncio.sleep(self._flush_interval)
                await self._flush_once()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.error("HeartbeatBuffer flush failed: %s", e)

    async def _flush_once(self) -> None:
        async with self._lock:
            if not self._pending:
                return
            batch = list(self._pending)
            self._pending.clear()

        try:
            n = await self._database.flush_heartbeats(batch, datetime.now())
            if n:
                logger.debug("Flushed %d heartbeats", n)
        except Exception as e:
            logger.error("flush_heartbeats(%d ids) failed: %s", len(batch), e)
            # Re-queue so we try again next tick. Loss budget tolerates this.
            async with self._lock:
                self._pending.update(batch)
