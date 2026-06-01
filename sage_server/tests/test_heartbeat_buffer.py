"""Tests for sage_server.heartbeat_buffer.HeartbeatBuffer."""

import asyncio
from datetime import datetime
from unittest.mock import AsyncMock

import pytest

from sage_server.heartbeat_buffer import HeartbeatBuffer


class _FakeBackend:
    def __init__(self) -> None:
        self.flushed: list = []
        self.flush_heartbeats = AsyncMock(side_effect=self._flush_impl)

    async def _flush_impl(self, task_ids, at):
        self.flushed.append((list(task_ids), at))
        return len(task_ids)


@pytest.mark.asyncio
async def test_records_dedupe_into_single_batch():
    """Duplicate task_ids collapse to one entry per flush — the whole point."""
    backend = _FakeBackend()
    buf = HeartbeatBuffer(backend, flush_interval=0.05)

    for _ in range(10):
        buf.record("t-1")
        buf.record("t-2")

    await buf.start()
    await asyncio.sleep(0.15)  # let one flush land
    await buf.stop()

    flushed_ids = sorted(backend.flushed[0][0])
    assert flushed_ids == ["t-1", "t-2"]


@pytest.mark.asyncio
async def test_no_flush_when_empty():
    """Idle buffer must not hit the database."""
    backend = _FakeBackend()
    buf = HeartbeatBuffer(backend, flush_interval=0.05)
    await buf.start()
    await asyncio.sleep(0.15)
    await buf.stop()
    backend.flush_heartbeats.assert_not_called()


@pytest.mark.asyncio
async def test_stop_drains_remaining_buffer():
    """Heartbeats recorded between flushes must not vanish on shutdown."""
    backend = _FakeBackend()
    buf = HeartbeatBuffer(backend, flush_interval=10.0)  # would never fire in test
    await buf.start()
    buf.record("t-last")
    await buf.stop()
    backend.flush_heartbeats.assert_called_once()
    assert backend.flushed[0][0] == ["t-last"]


@pytest.mark.asyncio
async def test_failed_flush_requeues():
    """If the DB flush raises, the batch goes back on the queue."""
    backend = _FakeBackend()
    call_count = {"n": 0}

    async def flaky(task_ids, at):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise RuntimeError("transient db error")
        return len(task_ids)

    backend.flush_heartbeats = AsyncMock(side_effect=flaky)

    buf = HeartbeatBuffer(backend, flush_interval=0.05)
    buf.record("t-1")
    await buf.start()
    await asyncio.sleep(0.2)  # at least two flush ticks
    await buf.stop()

    assert call_count["n"] >= 2  # first failed, second drained the requeue
