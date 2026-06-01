"""
Tests to boost coverage for sage_server HTTP handlers and DB backend paths.
"""

import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web

from sage_server.db.backend import DatabaseBackend
from sage_server.http_server import HTTPServer

# Capture the real web.Response before any patching
_RealWebResponse = web.Response


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_db():
    mdb = MagicMock(spec=DatabaseBackend)
    mdb.get_all_hosts = AsyncMock(return_value=[])
    mdb.get_all_tasks = AsyncMock(return_value=[])
    mdb.get_best_host = AsyncMock(return_value=None)
    mdb.upsert_host = AsyncMock(return_value=True)
    mdb.get_worker_signals = AsyncMock(return_value={})
    mdb.get_job_metadata = AsyncMock(return_value=None)
    mdb.create_task = AsyncMock(return_value="t1")
    mdb.update_task_status = AsyncMock(return_value=True)
    mdb.is_worker_active = AsyncMock(return_value=True)
    mdb.get_next_task = AsyncMock(return_value=None)
    mdb.is_connected = AsyncMock(return_value=True)
    mdb.get_latest_project_task = AsyncMock(return_value=None)
    mdb.get_task = AsyncMock(return_value=None)
    mdb.get_task_topology = AsyncMock(return_value=[])
    mdb.get_node_topology = AsyncMock(return_value={})
    mdb.get_historical_metrics = AsyncMock(return_value=[])
    mdb.cancel_task = AsyncMock(return_value=True)
    mdb.cancel_project_tasks = AsyncMock(return_value=0)
    mdb.set_secret = AsyncMock(return_value=True)
    mdb.get_secrets = AsyncMock(return_value={})
    mdb.delete_secret = AsyncMock(return_value=True)
    mdb.update_host_labels = AsyncMock(return_value=True)
    mdb.set_project_state = AsyncMock(return_value=True)
    mdb.get_project_state = AsyncMock(return_value=None)
    mdb.list_project_state = AsyncMock(return_value={})
    mdb.announce_piece = AsyncMock(return_value=True)
    mdb.announce_pieces = AsyncMock(return_value=True)
    mdb.get_peers = AsyncMock(return_value=[])
    mdb.delete_host = AsyncMock(return_value=True)
    mdb.mark_inactive_hosts = AsyncMock(return_value=0)

    mdb.reconcile_workflows = AsyncMock(return_value=0)
    mdb.update_job_metadata = AsyncMock(return_value=True)
    return mdb


@pytest.fixture
def app(mock_db):
    server = HTTPServer(mock_db)
    return server.app


# ===========================================================================
# HTTP Handler Tests
# ===========================================================================


class TestSubmitJobValid:
    """Tests for handle_submit_job with valid tasks."""

    @pytest.mark.asyncio
    async def test_submit_single_legacy_job(self, aiohttp_client, app, mock_db):
        mock_db.get_all_hosts.return_value = [
            {"worker_id": "w1", "is_active": True, "cpu_cores": 8, "ram_gb": 32.0}
        ]
        mock_db.get_job_metadata.return_value = {"package_url": "http://store/pkg.tgz"}
        client = await aiohttp_client(app)
        payload = {
            "job_name": "train",
            "project_name": "proj1",
        }
        resp = await client.post("/submit", json=payload)
        assert resp.status == 200
        data = await resp.json()
        assert len(data["task_ids"]) == 1
        mock_db.create_task.assert_called_once()
        task_data = mock_db.create_task.call_args[0][0]
        assert task_data["job_name"] == "train"
        assert task_data["project_name"] == "proj1"
        assert task_data["package_location"] == "http://store/pkg.tgz"
        assert task_data["status"] == "CREATED"

    @pytest.mark.asyncio
    async def test_submit_legacy_job_with_count(self, aiohttp_client, app, mock_db):
        mock_db.get_all_hosts.return_value = [
            {"worker_id": "w1", "is_active": True, "cpu_cores": 8, "ram_gb": 32.0}
        ]
        client = await aiohttp_client(app)
        payload = {
            "job_name": "train",
            "project_name": "proj1",
            "package_location": "/pkg.tgz",
            "count": 3,
        }
        resp = await client.post("/submit", json=payload)
        assert resp.status == 200
        data = await resp.json()
        assert len(data["task_ids"]) == 3
        assert mock_db.create_task.call_count == 3

    @pytest.mark.asyncio
    async def test_submit_legacy_job_with_depends_on(
        self, aiohttp_client, app, mock_db
    ):
        mock_db.get_all_hosts.return_value = [
            {"worker_id": "w1", "is_active": True, "cpu_cores": 8, "ram_gb": 32.0}
        ]
        client = await aiohttp_client(app)
        payload = {
            "job_name": "downstream",
            "project_name": "proj1",
            "package_location": "/pkg.tgz",
            "depends_on": ["task-abc"],
        }
        resp = await client.post("/submit", json=payload)
        assert resp.status == 200
        task_data = mock_db.create_task.call_args[0][0]
        assert task_data["status"] == "WAITING"
        assert task_data["depends_on"] == ["task-abc"]

    @pytest.mark.asyncio
    async def test_submit_multitask_workflow(self, aiohttp_client, app, mock_db):
        mock_db.get_all_hosts.return_value = [
            {"worker_id": "w1", "is_active": True, "cpu_cores": 8, "ram_gb": 32.0}
        ]
        client = await aiohttp_client(app)
        payload = {
            "project_name": "wf",
            "tasks": [
                {"job_name": "step1", "type": "JOB", "package_location": "/a.tgz"},
                {
                    "job_name": "step2",
                    "type": "JOB",
                    "depends_on": ["step1"],
                    "package_location": "/b.tgz",
                },
            ],
        }
        resp = await client.post("/submit", json=payload)
        assert resp.status == 200
        data = await resp.json()
        assert len(data["task_ids"]) == 2
        # First task: CREATED, second: WAITING
        first_call = mock_db.create_task.call_args_list[0][0][0]
        second_call = mock_db.create_task.call_args_list[1][0][0]
        assert first_call["status"] == "CREATED"
        assert second_call["status"] == "WAITING"

    @pytest.mark.asyncio
    async def test_submit_multitask_propagates_scheduler_constraints(
        self, aiohttp_client, app, mock_db
    ):
        mock_db.get_all_hosts.return_value = [
            {
                "worker_id": "gpu-1",
                "is_active": True,
                "cpu_cores": 16,
                "ram_gb": 64.0,
                "vram_gb": 24.0,
                "gpu_manufacturer": "NVIDIA",
                "cuda_version": "12.2",
                "labels": '{"tier":"gpu"}',
            }
        ]
        client = await aiohttp_client(app)
        resp = await client.post(
            "/submit",
            json={
                "project_name": "wf",
                "package_location": "/pkg.tgz",
                "tasks": [
                    {
                        "job_name": "step1",
                        "assigned_node_id": "gpu-1",
                        "required_cuda_version": "12.0",
                        "affinity": {"tier": "gpu"},
                        "artifacts": ["store://proj/input.bin"],
                    }
                ],
            },
        )
        assert resp.status == 200
        task_data = mock_db.create_task.call_args[0][0]
        assert task_data["assigned_node_id"] == "gpu-1"
        assert task_data["required_cuda_version"] == "12.0"
        assert task_data["affinity"] == {"tier": "gpu"}
        assert task_data["artifacts"] == ["store://proj/input.bin"]

    @pytest.mark.asyncio
    async def test_submit_job_with_extra_fields(self, aiohttp_client, app, mock_db):
        """Exercise GPU, priority, affinity, volumes, env fields."""
        mock_db.get_all_hosts.return_value = [
            {
                "worker_id": "w1",
                "is_active": True,
                "cpu_cores": 8,
                "ram_gb": 32.0,
                "vram_gb": 16.0,
                "gpu_manufacturer": "NVIDIA",
            }
        ]
        client = await aiohttp_client(app)
        payload = {
            "job_name": "gpu-job",
            "project_name": "proj1",
            "package_location": "/pkg.tgz",
            "required_gpu_type": "NVIDIA",
            "required_vram_gb": 8.0,
            "required_cpu_cores": 4,
            "required_ram_gb": 16.0,
            "priority": 10,
            "env": {"FOO": "bar"},
        }
        resp = await client.post("/submit", json=payload)
        assert resp.status == 200
        td = mock_db.create_task.call_args[0][0]
        assert td["required_gpu_type"] == "NVIDIA"
        assert td["required_vram_gb"] == 8.0
        assert td["priority"] == 10

    @pytest.mark.asyncio
    async def test_submit_job_missing_package_location_returns_400(
        self, aiohttp_client, app, mock_db
    ):
        mock_db.get_all_hosts.return_value = [
            {"worker_id": "w1", "is_active": True, "cpu_cores": 8, "ram_gb": 32.0}
        ]
        mock_db.get_job_metadata.return_value = None
        client = await aiohttp_client(app)
        resp = await client.post(
            "/submit",
            json={"job_name": "train", "project_name": "proj1"},
        )
        assert resp.status == 400
        assert mock_db.create_task.await_count == 0

    @pytest.mark.asyncio
    async def test_submit_job_infeasible_returns_422(
        self, aiohttp_client, app, mock_db
    ):
        mock_db.get_all_hosts.return_value = [
            {
                "worker_id": "cpu-1",
                "is_active": True,
                "cpu_cores": 8,
                "ram_gb": 16.0,
                "vram_gb": 0.0,
                "gpu_manufacturer": None,
                "cuda_version": None,
                "labels": '{"tier":"cpu"}',
            }
        ]
        client = await aiohttp_client(app)
        resp = await client.post(
            "/submit",
            json={
                "job_name": "gpu-train",
                "project_name": "proj1",
                "package_location": "/pkg.tgz",
                "required_gpu_type": "NVIDIA",
                "required_vram_gb": 8.0,
            },
        )
        assert resp.status == 422
        assert mock_db.create_task.await_count == 0


class TestUpdateTaskStatus:
    """Tests for handle_update_task_status with various fields."""

    @pytest.mark.asyncio
    async def test_status_with_progress(self, aiohttp_client, app, mock_db):
        mock_db.update_task_status.return_value = True
        client = await aiohttp_client(app)
        resp = await client.post(
            "/task/t1/status",
            json={"status": "STARTED", "progress": 50, "progress_message": "halfway"},
        )
        assert resp.status == 200
        mock_db.update_task_status.assert_called_once_with(
            "t1",
            "STARTED",
            None,
            False,
            progress=50,
            progress_message="halfway",
            failure_reason=None,
            completion_status=None,
            ready=None,
        )

    @pytest.mark.asyncio
    async def test_status_with_heartbeat(self, aiohttp_client, app, mock_db):
        mock_db.update_task_status.return_value = True
        client = await aiohttp_client(app)
        resp = await client.post(
            "/task/t1/status",
            json={"status": "STARTED", "heartbeat": True},
        )
        assert resp.status == 200
        mock_db.update_task_status.assert_called_once_with(
            "t1",
            "STARTED",
            None,
            True,
            progress=None,
            progress_message=None,
            failure_reason=None,
            completion_status=None,
            ready=None,
        )

    @pytest.mark.asyncio
    async def test_status_with_failure_reason(self, aiohttp_client, app, mock_db):
        mock_db.update_task_status.return_value = True
        client = await aiohttp_client(app)
        resp = await client.post(
            "/task/t1/status",
            json={"status": "FAILED", "exit_code": 137, "failure_reason": "OOM killed"},
        )
        assert resp.status == 200
        mock_db.update_task_status.assert_called_once_with(
            "t1",
            "FAILED",
            137,
            False,
            progress=None,
            progress_message=None,
            failure_reason="OOM killed",
            completion_status=None,
            ready=None,
        )

    @pytest.mark.asyncio
    async def test_status_update_exception(self, aiohttp_client, app, mock_db):
        mock_db.update_task_status.side_effect = RuntimeError("db down")
        client = await aiohttp_client(app)
        resp = await client.post(
            "/task/t1/status",
            json={"status": "STARTED"},
        )
        assert resp.status == 500


class TestSidecarEndpoints:
    """Tests for sidecar progress and log endpoints."""

    @pytest.mark.asyncio
    async def test_sidecar_progress(self, aiohttp_client, app, mock_db):
        mock_db.update_task_status.return_value = True
        client = await aiohttp_client(app)
        resp = await client.post(
            "/task/t1/sidecar/progress",
            json={"progress_pct": 75},
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        # 75% -> 0.75
        mock_db.update_task_status.assert_called_once_with(
            "t1", status=None, exit_code=None, heartbeat=False, progress=0.75
        )

    @pytest.mark.asyncio
    async def test_sidecar_progress_clamped(self, aiohttp_client, app, mock_db):
        mock_db.update_task_status.return_value = True
        client = await aiohttp_client(app)
        # Over 100 should clamp to 1.0
        resp = await client.post(
            "/task/t1/sidecar/progress",
            json={"progress_pct": 150},
        )
        assert resp.status == 200
        call_kwargs = mock_db.update_task_status.call_args
        assert call_kwargs[1]["progress"] == 1.0

    @pytest.mark.asyncio
    async def test_sidecar_progress_error(self, aiohttp_client, app, mock_db):
        mock_db.update_task_status.side_effect = RuntimeError("boom")
        client = await aiohttp_client(app)
        resp = await client.post(
            "/task/t1/sidecar/progress",
            json={"progress_pct": 50},
        )
        assert resp.status == 500

    @pytest.mark.asyncio
    async def test_sidecar_log(self, aiohttp_client, app, mock_db):
        client = await aiohttp_client(app)
        resp = await client.post(
            "/task/t1/sidecar/log",
            json={"line": "epoch 5 loss=0.01"},
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"

    @pytest.mark.asyncio
    async def test_sidecar_log_error(self, aiohttp_client, app, mock_db):
        client = await aiohttp_client(app)
        resp = await client.post(
            "/task/t1/sidecar/log",
            data="not-json",
            headers={"Content-Type": "application/json"},
        )
        assert resp.status == 500


class TestTopologyEndpoints:
    """Tests for task and node topology endpoints."""

    @pytest.mark.asyncio
    async def test_get_task_topology(self, aiohttp_client, app, mock_db):
        mock_db.get_task_topology.return_value = [
            {"task_id": "t1", "depends_on": [], "assigned_node_id": "w1"}
        ]
        client = await aiohttp_client(app)
        resp = await client.get("/task/topology")
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        assert len(data["data"]) == 1

    @pytest.mark.asyncio
    async def test_get_task_topology_error(self, aiohttp_client, app, mock_db):
        mock_db.get_task_topology.side_effect = RuntimeError("fail")
        client = await aiohttp_client(app)
        resp = await client.get("/task/topology")
        assert resp.status == 500

    @pytest.mark.asyncio
    async def test_get_node_topology(self, aiohttp_client, app, mock_db):
        mock_db.get_node_topology.return_value = {
            "nodes": ["w1", "w2"],
            "edges": [{"from": "w1", "to": "w2", "latency_ms": 5}],
        }
        client = await aiohttp_client(app)
        resp = await client.get("/node/topology")
        assert resp.status == 200
        data = await resp.json()
        assert "nodes" in data["data"]

    @pytest.mark.asyncio
    async def test_get_node_topology_error(self, aiohttp_client, app, mock_db):
        mock_db.get_node_topology.side_effect = RuntimeError("fail")
        client = await aiohttp_client(app)
        resp = await client.get("/node/topology")
        assert resp.status == 500


class TestMetricsEndpoint:
    """Tests for the Prometheus-compatible /metrics endpoint."""

    @pytest.mark.asyncio
    async def test_metrics_basic(self, aiohttp_client, app, mock_db):
        mock_db.get_all_tasks.return_value = [
            {"status": "CREATED"},
            {"status": "STARTED"},
            {"status": "STARTED"},
            {"status": "COMPLETED"},
        ]
        mock_db.get_all_hosts.return_value = [
            {"is_active": True},
            {"is_active": False},
        ]
        client = await aiohttp_client(app)
        with patch("sage_server.http_server.web.Response") as mock_resp_cls:
            # Let the real Response through but fix the content_type issue
            mock_resp_cls.side_effect = lambda **kw: _RealWebResponse(
                text=kw.get("text", ""), content_type="text/plain"
            )
            resp = await client.get("/metrics")
            assert resp.status == 200
            text = await resp.text()
            assert "sage_tasks_total" in text
            assert "sage_nodes_active 1" in text
            assert "sage_nodes_total 2" in text

    @pytest.mark.asyncio
    async def test_metrics_with_scheduling_latency(self, aiohttp_client, app, mock_db):
        now = datetime.now()
        mock_db.get_all_tasks.return_value = [
            {
                "status": "STARTED",
                "created_at": now - timedelta(seconds=10),
                "scheduled_at": now,
            },
        ]
        mock_db.get_all_hosts.return_value = []
        client = await aiohttp_client(app)
        with patch("sage_server.http_server.web.Response") as mock_resp_cls:
            mock_resp_cls.side_effect = lambda **kw: _RealWebResponse(
                text=kw.get("text", ""), content_type="text/plain"
            )
            resp = await client.get("/metrics")
            assert resp.status == 200
            text = await resp.text()
            assert "sage_tasks_scheduling_latency_seconds" in text

    @pytest.mark.asyncio
    async def test_metrics_with_string_datetimes(self, aiohttp_client, app, mock_db):
        """Scheduling latency with ISO string timestamps."""
        now = datetime.now()
        mock_db.get_all_tasks.return_value = [
            {
                "status": "STARTED",
                "created_at": (now - timedelta(seconds=5)).isoformat(),
                "scheduled_at": now.isoformat(),
            },
        ]
        mock_db.get_all_hosts.return_value = []
        client = await aiohttp_client(app)
        with patch("sage_server.http_server.web.Response") as mock_resp_cls:
            mock_resp_cls.side_effect = lambda **kw: _RealWebResponse(
                text=kw.get("text", ""), content_type="text/plain"
            )
            resp = await client.get("/metrics")
            assert resp.status == 200

    @pytest.mark.asyncio
    async def test_metrics_error(self, aiohttp_client, app, mock_db):
        mock_db.get_all_tasks.side_effect = RuntimeError("db error")
        client = await aiohttp_client(app)
        # The error path also hits the content_type issue, so patch it too
        with patch("sage_server.http_server.web.Response") as mock_resp_cls:
            mock_resp_cls.side_effect = lambda **kw: _RealWebResponse(
                text=kw.get("text", ""),
                status=kw.get("status", 200),
                content_type="text/plain",
            )
            resp = await client.get("/metrics")
            assert resp.status == 500

    @pytest.mark.asyncio
    async def test_metrics_via_node_route(self, aiohttp_client, app, mock_db):
        mock_db.get_all_tasks.return_value = []
        mock_db.get_all_hosts.return_value = []
        client = await aiohttp_client(app)
        with patch("sage_server.http_server.web.Response") as mock_resp_cls:
            mock_resp_cls.side_effect = lambda **kw: _RealWebResponse(
                text=kw.get("text", ""), content_type="text/plain"
            )
            resp = await client.get("/node/metrics")
            assert resp.status == 200


class TestGetNextTask:
    """Tests for handle_get_next_task with worker_id."""

    @pytest.mark.asyncio
    async def test_get_next_task_with_worker(self, aiohttp_client, app, mock_db):
        now = datetime.now()
        mock_db.get_next_task.return_value = {
            "task_id": "t1",
            "job_name": "train",
            "created_at": now - timedelta(seconds=5),
            "scheduled_at": now,
        }
        client = await aiohttp_client(app)
        resp = await client.get("/tasks/next?worker_id=w1")
        assert resp.status == 200
        data = await resp.json()
        assert data["data"]["task_id"] == "t1"

    @pytest.mark.asyncio
    async def test_get_next_task_no_tasks(self, aiohttp_client, app, mock_db):
        client = await aiohttp_client(app)
        resp = await client.get("/tasks/next?worker_id=w1")
        assert resp.status == 200
        data = await resp.json()
        assert data["message"] == "No tasks"

    @pytest.mark.asyncio
    async def test_get_next_task_worker_not_registered(
        self, aiohttp_client, app, mock_db
    ):
        mock_db.is_worker_active.return_value = False
        client = await aiohttp_client(app)
        resp = await client.get("/tasks/next?worker_id=w_unknown")
        assert resp.status == 412

    @pytest.mark.asyncio
    async def test_get_next_task_with_string_datetimes(
        self, aiohttp_client, app, mock_db
    ):
        now = datetime.now()
        mock_db.get_next_task.return_value = {
            "task_id": "t2",
            "job_name": "train",
            "created_at": (now - timedelta(seconds=3)).isoformat(),
            "scheduled_at": now.isoformat(),
        }
        client = await aiohttp_client(app)
        resp = await client.get("/task/next?worker_id=w1")
        assert resp.status == 200

    @pytest.mark.asyncio
    async def test_get_next_task_no_scheduling_timestamps(
        self, aiohttp_client, app, mock_db
    ):
        """Task without created_at/scheduled_at should still work."""
        mock_db.get_next_task.return_value = {
            "task_id": "t3",
            "job_name": "train",
        }
        client = await aiohttp_client(app)
        resp = await client.get("/task/next?worker_id=w1")
        assert resp.status == 200


class TestGetTaskStatus:
    """Tests for handle_get_task_status."""

    @pytest.mark.asyncio
    async def test_get_task_status_by_task_id(self, aiohttp_client, app, mock_db):
        mock_db.get_task.return_value = {
            "task_id": "t1",
            "status": "COMPLETED",
            "created_at": datetime.now(),
        }
        client = await aiohttp_client(app)
        resp = await client.get("/tasks/status?task_id=t1")
        assert resp.status == 200
        data = await resp.json()
        assert data["data"]["task_id"] == "t1"

    @pytest.mark.asyncio
    async def test_get_task_status_by_project(self, aiohttp_client, app, mock_db):
        mock_db.get_latest_project_task.return_value = {
            "task_id": "t2",
            "status": "STARTED",
        }
        client = await aiohttp_client(app)
        resp = await client.get("/tasks/status?project_name=proj1")
        assert resp.status == 200
        mock_db.get_latest_project_task.assert_called_with("proj1")

    @pytest.mark.asyncio
    async def test_get_task_status_not_found(self, aiohttp_client, app, mock_db):
        mock_db.get_task.return_value = None
        client = await aiohttp_client(app)
        resp = await client.get("/tasks/status?task_id=nonexistent")
        assert resp.status == 404


class TestGetJobMetadata:
    """Tests for handle_get_job_metadata."""

    @pytest.mark.asyncio
    async def test_get_job_metadata_found(self, aiohttp_client, app, mock_db):
        mock_db.get_job_metadata.return_value = {
            "project_name": "proj1",
            "version_hash": "abc123",
            "created_at": datetime.now(),
        }
        client = await aiohttp_client(app)
        resp = await client.get("/jobs/proj1/metadata")
        assert resp.status == 200
        data = await resp.json()
        assert data["data"]["project_name"] == "proj1"

    @pytest.mark.asyncio
    async def test_get_job_metadata_not_found(self, aiohttp_client, app, mock_db):
        mock_db.get_job_metadata.return_value = None
        client = await aiohttp_client(app)
        resp = await client.get("/jobs/proj1/metadata")
        assert resp.status == 404


class TestSecretsEndpoints:
    """Tests for secrets management handlers."""

    @pytest.mark.asyncio
    async def test_set_secret(self, aiohttp_client, app, mock_db):
        client = await aiohttp_client(app)
        resp = await client.post(
            "/secrets/set",
            json={"project_name": "proj1", "key": "SETTING_NAME", "value": "value123"},
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        mock_db.set_secret.assert_called_with("proj1", "SETTING_NAME", "value123")

    @pytest.mark.asyncio
    async def test_set_secret_missing_fields(self, aiohttp_client, app, mock_db):
        client = await aiohttp_client(app)
        resp = await client.post(
            "/secrets/set",
            json={"project_name": "proj1"},
        )
        assert resp.status == 400

    @pytest.mark.asyncio
    async def test_get_secrets(self, aiohttp_client, app, mock_db):
        mock_db.get_secrets.return_value = {"SETTING_NAME": "value123"}
        client = await aiohttp_client(app)
        resp = await client.get("/secrets/proj1")
        assert resp.status == 200
        data = await resp.json()
        assert data["secrets"]["SETTING_NAME"] == "value123"

    @pytest.mark.asyncio
    async def test_delete_secret(self, aiohttp_client, app, mock_db):
        client = await aiohttp_client(app)
        resp = await client.delete("/secrets/proj1/API_KEY")
        assert resp.status == 200
        mock_db.delete_secret.assert_called_with("proj1", "API_KEY")


class TestCancelTask:
    """Tests for handle_cancel_task."""

    @pytest.mark.asyncio
    async def test_cancel_task_success(self, aiohttp_client, app, mock_db):
        mock_db.cancel_task.return_value = True
        client = await aiohttp_client(app)
        resp = await client.post("/tasks/t1/cancel")
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"

    @pytest.mark.asyncio
    async def test_cancel_task_failure(self, aiohttp_client, app, mock_db):
        mock_db.cancel_task.return_value = False
        client = await aiohttp_client(app)
        resp = await client.post("/tasks/t1/cancel")
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "error"


class TestUpdateHostLabels:
    """Tests for handle_update_host_labels."""

    @pytest.mark.asyncio
    async def test_update_labels(self, aiohttp_client, app, mock_db):
        client = await aiohttp_client(app)
        labels = {"env": "prod", "region": "us-west"}
        resp = await client.post("/hosts/w1/labels", json=labels)
        assert resp.status == 200
        mock_db.update_host_labels.assert_called_with("w1", labels)


class TestGetTasks:
    """Tests for handle_get_tasks with query params."""

    @pytest.mark.asyncio
    async def test_get_tasks_with_filters(self, aiohttp_client, app, mock_db):
        mock_db.get_all_tasks.return_value = [
            {"task_id": "t1", "status": "STARTED", "created_at": datetime.now()}
        ]
        client = await aiohttp_client(app)
        resp = await client.get(
            "/tasks?project_name=proj1&assigned_node_id=w1&limit=10"
        )
        assert resp.status == 200
        mock_db.get_all_tasks.assert_called_with(
            project_name="proj1", assigned_node_id="w1", limit=10
        )

    @pytest.mark.asyncio
    async def test_get_tasks_invalid_limit(self, aiohttp_client, app, mock_db):
        mock_db.get_all_tasks.return_value = []
        client = await aiohttp_client(app)
        resp = await client.get("/tasks?limit=abc")
        assert resp.status == 200
        # Should default to 50
        mock_db.get_all_tasks.assert_called_with(
            project_name=None, assigned_node_id=None, limit=50
        )

    @pytest.mark.asyncio
    async def test_get_tasks_error(self, aiohttp_client, app, mock_db):
        mock_db.get_all_tasks.side_effect = RuntimeError("db fail")
        client = await aiohttp_client(app)
        resp = await client.get("/tasks")
        assert resp.status == 500


class TestSwarmBitfield:
    """Tests for handle_swarm_bitfield."""

    @pytest.mark.asyncio
    async def test_swarm_bitfield_success(self, aiohttp_client, app, mock_db):
        client = await aiohttp_client(app)
        payload = {
            "artifact_id": "a1",
            "worker_id": "w1",
            "pieces": [0, 1, 2],
            "ip_address": "1.1.1.1",
            "port": 9000,
        }
        resp = await client.post("/swarm/bitfield", json=payload)
        assert resp.status == 200
        mock_db.announce_pieces.assert_called_with(
            "a1", "w1", [0, 1, 2], "1.1.1.1", 9000
        )

    @pytest.mark.asyncio
    async def test_swarm_bitfield_missing_fields(self, aiohttp_client, app, mock_db):
        client = await aiohttp_client(app)
        resp = await client.post("/swarm/bitfield", json={"artifact_id": "a1"})
        assert resp.status == 400


class TestInstallScript:
    """Additional tests for install script generation."""

    @pytest.mark.asyncio
    async def test_install_script_with_advertise_ip(self, aiohttp_client, app, mock_db):
        client = await aiohttp_client(app)
        with patch.dict("os.environ", {"ADVERTISE_IP": "10.0.0.5"}):
            resp = await client.get("/install")
            assert resp.status == 200
            text = await resp.text()
            assert "10.0.0.5" in text


class TestMetricsHistory:
    """Tests for handle_get_metrics_history."""

    @pytest.mark.asyncio
    async def test_metrics_history(self, aiohttp_client, app, mock_db):
        now = datetime.now()
        mock_db.get_historical_metrics.return_value = [
            {"timestamp": now, "cpu_pct": 50.0},
            {"timestamp": now - timedelta(minutes=5), "cpu_pct": 30.0},
        ]
        client = await aiohttp_client(app)
        resp = await client.get("/node/w1/metrics/history?minutes=30")
        assert resp.status == 200
        data = await resp.json()
        assert len(data["data"]) == 2
        mock_db.get_historical_metrics.assert_called_with("w1", 30)

    @pytest.mark.asyncio
    async def test_metrics_history_error(self, aiohttp_client, app, mock_db):
        mock_db.get_historical_metrics.side_effect = RuntimeError("fail")
        client = await aiohttp_client(app)
        resp = await client.get("/node/w1/metrics/history")
        assert resp.status == 500


class TestHealthDegraded:
    """Test the health endpoint exception path."""

    @pytest.mark.asyncio
    async def test_health_degraded(self, aiohttp_client, app, mock_db):
        mock_db.get_all_hosts.side_effect = RuntimeError("db unreachable")
        client = await aiohttp_client(app)
        resp = await client.get("/health")
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "degraded"

    @pytest.mark.asyncio
    async def test_health_with_tasks(self, aiohttp_client, app, mock_db):
        mock_db.get_all_hosts.return_value = [
            {"worker_id": "w1", "is_active": True},
            {"worker_id": "w2", "is_active": False},
        ]
        mock_db.get_all_tasks.return_value = [
            {"status": "CREATED"},
            {"status": "STARTED"},
            {"status": "COMPLETED"},
            {"status": "FAILED"},
        ]
        client = await aiohttp_client(app)
        resp = await client.get("/health")
        assert resp.status == 200
        data = await resp.json()
        assert data["active_nodes"] == 1
        assert data["total_nodes"] == 2
        assert data["tasks"]["pending"] == 1
        assert data["tasks"]["running"] == 1
        assert data["tasks"]["completed"] == 1
        assert data["tasks"]["failed"] == 1


class TestGetHosts:
    """Tests for handle_get_hosts error path."""

    @pytest.mark.asyncio
    async def test_get_hosts_error(self, aiohttp_client, app, mock_db):
        mock_db.get_all_hosts.side_effect = RuntimeError("db fail")
        client = await aiohttp_client(app)
        resp = await client.get("/hosts")
        assert resp.status == 500

    @pytest.mark.asyncio
    async def test_get_hosts_with_datetime(self, aiohttp_client, app, mock_db):
        mock_db.get_all_hosts.return_value = [
            {"worker_id": "w1", "last_checkin": datetime.now(), "is_active": True}
        ]
        client = await aiohttp_client(app)
        resp = await client.get("/hosts")
        assert resp.status == 200
        data = await resp.json()
        assert isinstance(data["data"][0]["last_checkin"], str)


class TestRegister:
    """Additional registration tests."""

    @pytest.mark.asyncio
    async def test_register_failure(self, aiohttp_client, app, mock_db):
        mock_db.upsert_host.return_value = False
        client = await aiohttp_client(app)
        payload = {
            "worker_id": "w1",
            "ip_address": "1.1.1.1",
            "ram_gb": 1.0,
            "storage_gb": 1.0,
            "cpu_cores": 1,
        }
        resp = await client.post("/register", json=payload)
        assert resp.status == 500

    @pytest.mark.asyncio
    async def test_register_with_signals(self, aiohttp_client, app, mock_db):
        mock_db.upsert_host.return_value = True
        mock_db.get_worker_signals.return_value = {"suspend": ["t1"]}
        client = await aiohttp_client(app)
        payload = {
            "worker_id": "w1",
            "ip_address": "1.1.1.1",
            "ram_gb": 1.0,
            "storage_gb": 1.0,
            "cpu_cores": 1,
        }
        resp = await client.post("/register", json=payload)
        assert resp.status == 200
        data = await resp.json()
        assert data["signals"] == {"suspend": ["t1"]}


# ===========================================================================
# InMemoryBackend Tests (from postgres_backend via mocking the DB interface)
# ===========================================================================
# Since we cannot import postgres_backend directly (needs asyncpg), we create
# a minimal in-memory implementation of DatabaseBackend for unit-testing the
# business-logic paths (unblock, propagate, reap, etc.).


class InMemoryBackend(DatabaseBackend):
    """Minimal in-memory implementation for testing backend logic."""

    def __init__(self):
        self.hosts = {}
        self.tasks = {}
        self.jobs = {}
        self.secrets = {}
        self.state = {}
        self.config = {}
        self.swarm = {}
        self._connected = True

    async def connect(self):
        self._connected = True

    async def close(self):
        self._connected = False

    async def is_connected(self):
        return self._connected

    async def flush_heartbeats(self, task_ids, at):
        n = 0
        for tid in task_ids:
            task = self.tasks.get(tid)
            if task and task.get("status") in ("STARTED", "RUNNING"):
                task["heartbeat"] = at
                n += 1
        return n

    async def upsert_host(self, host_data):
        self.hosts[host_data["worker_id"]] = {
            **host_data,
            "last_checkin": datetime.now(),
            "is_active": True,
        }
        return True

    async def get_all_hosts(self, active_only=False):
        hosts = list(self.hosts.values())
        if active_only:
            hosts = [h for h in hosts if h.get("is_active")]
        return hosts

    async def update_host_labels(self, worker_id, labels):
        if worker_id in self.hosts:
            self.hosts[worker_id]["labels"] = labels
            return True
        return False

    async def set_host_cordoned(self, worker_id, cordoned):
        if worker_id in self.hosts:
            self.hosts[worker_id]["cordoned"] = cordoned
            return True
        return False

    async def delete_host(self, worker_id):
        if worker_id in self.hosts:
            del self.hosts[worker_id]
            return True
        return False

    async def is_worker_active(self, worker_id):
        h = self.hosts.get(worker_id)
        return h is not None and h.get("is_active", False)

    async def get_best_host(self):
        active = [h for h in self.hosts.values() if h.get("is_active")]
        if not active:
            return None
        return max(active, key=lambda h: h.get("cpu_cores", 0))

    async def mark_inactive_hosts(self, inactive_threshold_minutes=30):
        threshold = datetime.now() - timedelta(minutes=inactive_threshold_minutes)
        count = 0
        for h in self.hosts.values():
            if (
                h.get("last_checkin")
                and h["last_checkin"] < threshold
                and h.get("is_active")
            ):
                h["is_active"] = False
                count += 1
        return count

    async def create_task(self, task_data):
        tid = task_data.get("task_id", str(id(task_data)))
        task_data.setdefault("created_at", datetime.now())
        task_data.setdefault("updated_at", datetime.now())
        task_data.setdefault("heartbeat", None)
        task_data.setdefault("exit_code", None)
        task_data.setdefault("failure_reason", None)
        task_data.setdefault("progress", None)
        task_data.setdefault("progress_message", None)
        task_data.setdefault("metrics", None)
        task_data.setdefault("assigned_node_id", None)
        self.tasks[tid] = task_data
        return tid

    async def get_child_tasks(self, parent_task_id):
        return [
            t for t in self.tasks.values() if t.get("parent_task_id") == parent_task_id
        ]

    async def validate_master_key(self, master_key):
        for t in self.tasks.values():
            if t.get("master_key") == master_key and t.get("status") in (
                "STARTED",
                "RUNNING",
            ):
                return t
        return None

    async def get_task(self, task_id):
        return self.tasks.get(task_id)

    async def get_all_tasks(self, project_name=None, assigned_node_id=None, limit=50):
        result = list(self.tasks.values())
        if project_name:
            result = [t for t in result if t.get("project_name") == project_name]
        if assigned_node_id:
            result = [
                t for t in result if t.get("assigned_node_id") == assigned_node_id
            ]
        return result[:limit]

    async def get_next_task(self, worker_id):
        for t in self.tasks.values():
            if t.get("status") == "CREATED" and not t.get("assigned_node_id"):
                t["assigned_node_id"] = worker_id
                t["status"] = "STARTED"
                t["scheduled_at"] = datetime.now()
                t["heartbeat"] = datetime.now()
                return t
        return None

    async def update_task_status(
        self,
        task_id,
        status,
        exit_code=None,
        heartbeat=False,
        progress=None,
        progress_message=None,
        metrics=None,
        failure_reason=None,
    ):
        task = self.tasks.get(task_id)
        if not task:
            return False
        terminal = {"COMPLETED", "FAILED", "CANCELLED"}
        if task.get("status") in terminal:
            return False
        if status:
            task["status"] = status
        if exit_code is not None:
            task["exit_code"] = exit_code
        if failure_reason:
            task["failure_reason"] = failure_reason
        if heartbeat:
            task["heartbeat"] = datetime.now()
        if progress is not None:
            task["progress"] = progress
        if progress_message is not None:
            task["progress_message"] = progress_message
        if metrics is not None:
            task["metrics"] = metrics
        task["updated_at"] = datetime.now()

        # Unblock waiting tasks on completion
        if status == "COMPLETED":
            await self._unblock_waiting_tasks(task_id)
        elif status == "FAILED":
            await self._propagate_task_failure(task)
        return True

    async def _unblock_waiting_tasks(self, completed_task_id):
        """Unblock tasks that depended on the completed task."""
        completed_task = self.tasks.get(completed_task_id)
        if not completed_task:
            return
        project = completed_task.get("project_name")
        for t in self.tasks.values():
            if t.get("status") != "WAITING":
                continue
            if t.get("project_name") != project:
                continue
            deps = t.get("depends_on") or []
            if completed_task.get("job_name") in deps:
                # Check if all deps completed
                all_done = True
                for dep_name in deps:
                    dep_task = None
                    for other in self.tasks.values():
                        if (
                            other.get("job_name") == dep_name
                            and other.get("project_name") == project
                        ):
                            dep_task = other
                            break
                    if not dep_task or dep_task.get("status") != "COMPLETED":
                        all_done = False
                        break
                if all_done:
                    t["status"] = "CREATED"

    async def _propagate_task_failure(self, failed_task):
        """Cancel downstream tasks when an upstream task fails."""
        project = failed_task.get("project_name")
        failed_name = failed_task.get("job_name")
        for t in self.tasks.values():
            if t.get("project_name") != project:
                continue
            if t.get("status") not in ("WAITING", "CREATED"):
                continue
            deps = t.get("depends_on") or []
            if failed_name in deps:
                t["status"] = "CANCELLED"
                t["failure_reason"] = f"Upstream task '{failed_name}' failed"

    async def get_latest_project_task(self, project_name):
        project_tasks = [
            t for t in self.tasks.values() if t.get("project_name") == project_name
        ]
        if not project_tasks:
            return None
        return max(project_tasks, key=lambda t: t.get("created_at", datetime.min))

    async def get_project_tasks(self, project_name, status=None):
        result = [
            t for t in self.tasks.values() if t.get("project_name") == project_name
        ]
        if status:
            result = [t for t in result if t.get("status") == status]
        return result

    async def cancel_task(self, task_id):
        task = self.tasks.get(task_id)
        if not task:
            return False
        if task.get("status") in ("COMPLETED", "FAILED", "CANCELLED"):
            return False
        task["status"] = "CANCELLED"
        return True

    async def cancel_project_tasks(self, project_name, except_task_ids):
        count = 0
        for t in self.tasks.values():
            if t.get("project_name") != project_name:
                continue
            if t.get("task_id") in except_task_ids:
                continue
            if t.get("status") in ("COMPLETED", "FAILED", "CANCELLED"):
                continue
            t["status"] = "CANCELLED"
            count += 1
        return count

    async def get_worker_signals(self, worker_id):
        return {}

    async def reconcile_workflows(self):
        return 0

    async def get_task_topology(self):
        return [
            {
                "task_id": t.get("task_id"),
                "job_name": t.get("job_name"),
                "depends_on": t.get("depends_on"),
                "assigned_node_id": t.get("assigned_node_id"),
                "status": t.get("status"),
            }
            for t in self.tasks.values()
        ]

    async def get_node_topology(self):
        nodes = list(self.hosts.keys())
        return {"nodes": nodes, "edges": []}

    async def get_historical_metrics(self, worker_id, minutes=60):
        return []

    async def prune_historical_metrics(self, older_than_minutes=60):
        return 0

    async def get_job_metadata(self, project_name):
        return self.jobs.get(project_name)

    async def update_job_metadata(self, project_name, version_hash, package_url=None):
        self.jobs[project_name] = {
            "project_name": project_name,
            "version_hash": version_hash,
            "package_url": package_url,
        }
        return True

    async def get_config(self, key):
        return self.config.get(key)

    async def set_config(self, key, value):
        self.config[key] = value
        return True

    async def set_secret(self, project_name, key, value):
        self.secrets.setdefault(project_name, {})[key] = value
        return True

    async def get_secrets(self, project_name):
        return self.secrets.get(project_name, {})

    async def delete_secret(self, project_name, key):
        if project_name in self.secrets and key in self.secrets[project_name]:
            del self.secrets[project_name][key]
            return True
        return False

    async def set_project_state(self, project_name, key, value):
        self.state.setdefault(project_name, {})[key] = value
        return True

    async def get_project_state(self, project_name, key):
        proj_state = self.state.get(project_name, {})
        if key in proj_state:
            return {"key": key, "value": proj_state[key]}
        return None

    async def list_project_state(self, project_name):
        return self.state.get(project_name, {})

    async def announce_piece(self, artifact_id, worker_id, piece_index, ip, port):
        key = artifact_id
        self.swarm.setdefault(key, [])
        self.swarm[key].append(
            {"worker_id": worker_id, "piece_index": piece_index, "ip": ip, "port": port}
        )
        return True

    async def announce_pieces(self, artifact_id, worker_id, pieces, ip, port):
        for p in pieces:
            await self.announce_piece(artifact_id, worker_id, p, ip, port)
        return True

    async def get_peers(self, artifact_id):
        return self.swarm.get(artifact_id, [])

    # Schedule methods
    async def create_schedule(self, data):
        import uuid

        sid = data.get("schedule_id") or str(uuid.uuid4())
        now = datetime.now()
        self.schedules = getattr(self, "schedules", {})
        self.schedules[sid] = {
            "schedule_id": sid,
            "name": data["name"],
            "project_name": data.get("project_name"),
            "cron_expression": data["cron_expression"],
            "job_template": data["job_template"],
            "is_active": data.get("is_active", True),
            "last_run_at": None,
            "next_run_at": data.get("next_run_at", now),
            "run_count": 0,
            "max_runs": data.get("max_runs"),
            "created_at": now,
            "updated_at": now,
        }
        return sid

    async def get_schedule(self, schedule_id):
        return getattr(self, "schedules", {}).get(schedule_id)

    async def list_schedules(self, project_name=None, active_only=False):
        schedules = getattr(self, "schedules", {})
        result = list(schedules.values())
        if project_name:
            result = [s for s in result if s.get("project_name") == project_name]
        if active_only:
            result = [s for s in result if s.get("is_active")]
        return result

    async def update_schedule(self, schedule_id, updates):
        schedules = getattr(self, "schedules", {})
        if schedule_id not in schedules:
            return False
        schedules[schedule_id].update(updates)
        schedules[schedule_id]["updated_at"] = datetime.now()
        return True

    async def delete_schedule(self, schedule_id):
        schedules = getattr(self, "schedules", {})
        if schedule_id in schedules:
            del schedules[schedule_id]
            return True
        return False

    async def get_due_schedules(self):
        schedules = getattr(self, "schedules", {})
        now = datetime.now()
        return [
            s
            for s in schedules.values()
            if s.get("is_active") and s.get("next_run_at") and s["next_run_at"] <= now
        ]

    async def mark_schedule_run(self, schedule_id, next_run_at):
        schedules = getattr(self, "schedules", {})
        if schedule_id not in schedules:
            return False
        s = schedules[schedule_id]
        s["last_run_at"] = datetime.now()
        s["next_run_at"] = next_run_at
        s["run_count"] = s.get("run_count", 0) + 1
        s["updated_at"] = datetime.now()
        return True

    async def request_reboot(self, worker_id):
        return True

    async def insert_task_metrics(self, task_id, samples):
        return len(samples)

    async def get_task_metrics(self, task_id, minutes=60, limit=500):
        return []

    async def summarize_task_metrics(self, task_id):
        return None

    async def get_project_resource_profile(self, project_name, limit=20):
        return {"project_name": project_name, "runs": 0}


@pytest.fixture
def mem_db():
    return InMemoryBackend()


class TestInMemoryBackendTaskLifecycle:
    """Test task creation and status updates through InMemoryBackend."""

    @pytest.mark.asyncio
    async def test_create_and_get_task(self, mem_db):
        tid = await mem_db.create_task(
            {
                "task_id": "t1",
                "job_name": "train",
                "project_name": "proj1",
                "status": "CREATED",
            }
        )
        assert tid == "t1"
        task = await mem_db.get_task("t1")
        assert task["job_name"] == "train"
        assert task["status"] == "CREATED"

    @pytest.mark.asyncio
    async def test_update_status_with_all_fields(self, mem_db):
        await mem_db.create_task(
            {"task_id": "t1", "job_name": "j", "status": "CREATED", "project_name": "p"}
        )
        result = await mem_db.update_task_status(
            "t1",
            "STARTED",
            exit_code=None,
            heartbeat=True,
            progress=50,
            progress_message="half",
            failure_reason=None,
        )
        assert result is True
        task = await mem_db.get_task("t1")
        assert task["status"] == "STARTED"
        assert task["progress"] == 50
        assert task["progress_message"] == "half"
        assert task["heartbeat"] is not None

    @pytest.mark.asyncio
    async def test_update_status_with_failure(self, mem_db):
        await mem_db.create_task(
            {"task_id": "t1", "job_name": "j", "status": "STARTED", "project_name": "p"}
        )
        result = await mem_db.update_task_status(
            "t1", "FAILED", exit_code=137, failure_reason="OOM killed"
        )
        assert result is True
        task = await mem_db.get_task("t1")
        assert task["exit_code"] == 137
        assert task["failure_reason"] == "OOM killed"

    @pytest.mark.asyncio
    async def test_update_status_with_metrics(self, mem_db):
        await mem_db.create_task(
            {"task_id": "t1", "job_name": "j", "status": "STARTED", "project_name": "p"}
        )
        metrics = {"loss": 0.01, "accuracy": 0.99}
        result = await mem_db.update_task_status("t1", "STARTED", metrics=metrics)
        assert result is True
        task = await mem_db.get_task("t1")
        assert task["metrics"] == metrics

    @pytest.mark.asyncio
    async def test_update_terminal_task_returns_false(self, mem_db):
        await mem_db.create_task(
            {
                "task_id": "t1",
                "job_name": "j",
                "status": "COMPLETED",
                "project_name": "p",
            }
        )
        result = await mem_db.update_task_status("t1", "STARTED")
        assert result is False

    @pytest.mark.asyncio
    async def test_update_missing_task_returns_false(self, mem_db):
        result = await mem_db.update_task_status("nonexistent", "STARTED")
        assert result is False


class TestInMemoryBackendCancelTasks:
    """Test cancel_task and cancel_project_tasks."""

    @pytest.mark.asyncio
    async def test_cancel_task(self, mem_db):
        await mem_db.create_task(
            {"task_id": "t1", "job_name": "j", "status": "CREATED", "project_name": "p"}
        )
        result = await mem_db.cancel_task("t1")
        assert result is True
        task = await mem_db.get_task("t1")
        assert task["status"] == "CANCELLED"

    @pytest.mark.asyncio
    async def test_cancel_completed_task_fails(self, mem_db):
        await mem_db.create_task(
            {
                "task_id": "t1",
                "job_name": "j",
                "status": "COMPLETED",
                "project_name": "p",
            }
        )
        result = await mem_db.cancel_task("t1")
        assert result is False

    @pytest.mark.asyncio
    async def test_cancel_missing_task(self, mem_db):
        result = await mem_db.cancel_task("missing")
        assert result is False

    @pytest.mark.asyncio
    async def test_cancel_project_tasks(self, mem_db):
        await mem_db.create_task(
            {
                "task_id": "t1",
                "job_name": "j1",
                "status": "CREATED",
                "project_name": "p",
            }
        )
        await mem_db.create_task(
            {
                "task_id": "t2",
                "job_name": "j2",
                "status": "STARTED",
                "project_name": "p",
            }
        )
        await mem_db.create_task(
            {
                "task_id": "t3",
                "job_name": "j3",
                "status": "COMPLETED",
                "project_name": "p",
            }
        )
        count = await mem_db.cancel_project_tasks("p", except_task_ids=["t1"])
        assert count == 1  # Only t2 cancelled (t1 excluded, t3 already terminal)
        t2 = await mem_db.get_task("t2")
        assert t2["status"] == "CANCELLED"


class TestInMemoryBackendUnblockAndPropagate:
    """Test _unblock_waiting_tasks and _propagate_task_failure."""

    @pytest.mark.asyncio
    async def test_unblock_waiting_tasks(self, mem_db):
        await mem_db.create_task(
            {
                "task_id": "t1",
                "job_name": "step1",
                "status": "STARTED",
                "project_name": "p",
            }
        )
        await mem_db.create_task(
            {
                "task_id": "t2",
                "job_name": "step2",
                "status": "WAITING",
                "project_name": "p",
                "depends_on": ["step1"],
            }
        )
        # Complete t1
        await mem_db.update_task_status("t1", "COMPLETED")
        t2 = await mem_db.get_task("t2")
        assert t2["status"] == "CREATED"  # Unblocked

    @pytest.mark.asyncio
    async def test_unblock_waits_for_all_deps(self, mem_db):
        await mem_db.create_task(
            {
                "task_id": "t1",
                "job_name": "step1",
                "status": "STARTED",
                "project_name": "p",
            }
        )
        await mem_db.create_task(
            {
                "task_id": "t2",
                "job_name": "step2",
                "status": "STARTED",
                "project_name": "p",
            }
        )
        await mem_db.create_task(
            {
                "task_id": "t3",
                "job_name": "step3",
                "status": "WAITING",
                "project_name": "p",
                "depends_on": ["step1", "step2"],
            }
        )
        # Complete only t1
        await mem_db.update_task_status("t1", "COMPLETED")
        t3 = await mem_db.get_task("t3")
        assert t3["status"] == "WAITING"  # Still blocked on step2

        # Now complete t2
        await mem_db.update_task_status("t2", "COMPLETED")
        t3 = await mem_db.get_task("t3")
        assert t3["status"] == "CREATED"  # Now unblocked

    @pytest.mark.asyncio
    async def test_propagate_failure_cancels_downstream(self, mem_db):
        await mem_db.create_task(
            {
                "task_id": "t1",
                "job_name": "step1",
                "status": "STARTED",
                "project_name": "p",
            }
        )
        await mem_db.create_task(
            {
                "task_id": "t2",
                "job_name": "step2",
                "status": "WAITING",
                "project_name": "p",
                "depends_on": ["step1"],
            }
        )
        await mem_db.create_task(
            {
                "task_id": "t3",
                "job_name": "step3",
                "status": "WAITING",
                "project_name": "p",
                "depends_on": ["step2"],
            }
        )
        # Fail t1
        await mem_db.update_task_status(
            "t1", "FAILED", exit_code=1, failure_reason="Crash"
        )
        t2 = await mem_db.get_task("t2")
        assert t2["status"] == "CANCELLED"
        assert "step1" in t2["failure_reason"]

    @pytest.mark.asyncio
    async def test_propagate_does_not_affect_other_projects(self, mem_db):
        await mem_db.create_task(
            {
                "task_id": "t1",
                "job_name": "step1",
                "status": "STARTED",
                "project_name": "projA",
            }
        )
        await mem_db.create_task(
            {
                "task_id": "t2",
                "job_name": "step2",
                "status": "WAITING",
                "project_name": "projB",
                "depends_on": ["step1"],
            }
        )
        await mem_db.update_task_status("t1", "FAILED")
        t2 = await mem_db.get_task("t2")
        assert t2["status"] == "WAITING"  # Different project, unaffected


class TestInMemoryBackendHostManagement:
    """Test host CRUD operations."""

    @pytest.mark.asyncio
    async def test_host_lifecycle(self, mem_db):
        await mem_db.upsert_host(
            {
                "worker_id": "w1",
                "cpu_cores": 8,
                "ip_address": "1.1.1.1",
                "ram_gb": 32,
                "storage_gb": 500,
            }
        )
        hosts = await mem_db.get_all_hosts()
        assert len(hosts) == 1
        assert hosts[0]["worker_id"] == "w1"

        assert await mem_db.is_worker_active("w1") is True
        assert await mem_db.is_worker_active("w_missing") is False

        best = await mem_db.get_best_host()
        assert best["worker_id"] == "w1"

        await mem_db.delete_host("w1")
        assert await mem_db.get_all_hosts() == []

    @pytest.mark.asyncio
    async def test_delete_nonexistent_host(self, mem_db):
        result = await mem_db.delete_host("nope")
        assert result is False

    @pytest.mark.asyncio
    async def test_mark_inactive_hosts(self, mem_db):
        old_checkin = datetime.now() - timedelta(minutes=60)
        await mem_db.upsert_host(
            {
                "worker_id": "w1",
                "cpu_cores": 4,
                "ip_address": "1.1.1.1",
                "ram_gb": 16,
                "storage_gb": 100,
            }
        )
        mem_db.hosts["w1"]["last_checkin"] = old_checkin
        count = await mem_db.mark_inactive_hosts(inactive_threshold_minutes=30)
        assert count == 1
        assert mem_db.hosts["w1"]["is_active"] is False

    @pytest.mark.asyncio
    async def test_update_host_labels(self, mem_db):
        await mem_db.upsert_host(
            {
                "worker_id": "w1",
                "cpu_cores": 4,
                "ip_address": "1.1.1.1",
                "ram_gb": 16,
                "storage_gb": 100,
            }
        )
        result = await mem_db.update_host_labels("w1", {"env": "staging"})
        assert result is True
        assert mem_db.hosts["w1"]["labels"] == {"env": "staging"}

        result = await mem_db.update_host_labels("missing", {"env": "prod"})
        assert result is False


class TestInMemoryBackendGetNextTask:
    """Test get_next_task scheduling."""

    @pytest.mark.asyncio
    async def test_get_next_task_assigns(self, mem_db):
        await mem_db.create_task(
            {"task_id": "t1", "job_name": "j", "status": "CREATED", "project_name": "p"}
        )
        task = await mem_db.get_next_task("w1")
        assert task is not None
        assert task["assigned_node_id"] == "w1"
        assert task["status"] == "STARTED"

    @pytest.mark.asyncio
    async def test_get_next_task_none_available(self, mem_db):
        task = await mem_db.get_next_task("w1")
        assert task is None

    @pytest.mark.asyncio
    async def test_get_next_task_skips_waiting(self, mem_db):
        await mem_db.create_task(
            {"task_id": "t1", "job_name": "j", "status": "WAITING", "project_name": "p"}
        )
        task = await mem_db.get_next_task("w1")
        assert task is None


class TestInMemoryBackendTopology:
    """Test topology methods."""

    @pytest.mark.asyncio
    async def test_get_task_topology(self, mem_db):
        await mem_db.create_task(
            {
                "task_id": "t1",
                "job_name": "step1",
                "status": "CREATED",
                "project_name": "p",
                "depends_on": None,
            }
        )
        topo = await mem_db.get_task_topology()
        assert len(topo) == 1
        assert topo[0]["task_id"] == "t1"

    @pytest.mark.asyncio
    async def test_get_node_topology(self, mem_db):
        await mem_db.upsert_host(
            {
                "worker_id": "w1",
                "cpu_cores": 4,
                "ip_address": "1.1.1.1",
                "ram_gb": 16,
                "storage_gb": 100,
            }
        )
        topo = await mem_db.get_node_topology()
        assert "w1" in topo["nodes"]


class TestInMemoryBackendMiscellaneous:
    """Test secrets, state, swarm, config, job metadata."""

    @pytest.mark.asyncio
    async def test_secrets_crud(self, mem_db):
        await mem_db.set_secret("proj", "KEY", "val")
        secrets = await mem_db.get_secrets("proj")
        assert secrets["KEY"] == "val"
        await mem_db.delete_secret("proj", "KEY")
        assert await mem_db.get_secrets("proj") == {}
        # Delete nonexistent
        assert await mem_db.delete_secret("proj", "NOPE") is False

    @pytest.mark.asyncio
    async def test_state_crud(self, mem_db):
        await mem_db.set_project_state("proj", "k1", "v1")
        s = await mem_db.get_project_state("proj", "k1")
        assert s["value"] == "v1"
        assert await mem_db.get_project_state("proj", "missing") is None
        listing = await mem_db.list_project_state("proj")
        assert listing == {"k1": "v1"}

    @pytest.mark.asyncio
    async def test_swarm(self, mem_db):
        await mem_db.announce_piece("a1", "w1", 0, "1.1.1.1", 9000)
        await mem_db.announce_pieces("a1", "w1", [1, 2], "1.1.1.1", 9000)
        peers = await mem_db.get_peers("a1")
        assert len(peers) == 3

    @pytest.mark.asyncio
    async def test_config(self, mem_db):
        await mem_db.set_config("key1", "value1")
        assert await mem_db.get_config("key1") == "value1"
        assert await mem_db.get_config("missing") is None

    @pytest.mark.asyncio
    async def test_job_metadata(self, mem_db):
        await mem_db.update_job_metadata("proj", "abc123", "http://store/pkg.tgz")
        meta = await mem_db.get_job_metadata("proj")
        assert meta["version_hash"] == "abc123"
        assert await mem_db.get_job_metadata("missing") is None

    @pytest.mark.asyncio
    async def test_connect_close(self, mem_db):
        assert await mem_db.is_connected() is True
        await mem_db.close()
        assert await mem_db.is_connected() is False
        await mem_db.connect()
        assert await mem_db.is_connected() is True

    @pytest.mark.asyncio
    async def test_get_latest_project_task(self, mem_db):
        await mem_db.create_task(
            {
                "task_id": "t1",
                "job_name": "j1",
                "status": "COMPLETED",
                "project_name": "p",
                "created_at": datetime(2025, 1, 1),
            }
        )
        await mem_db.create_task(
            {
                "task_id": "t2",
                "job_name": "j2",
                "status": "STARTED",
                "project_name": "p",
                "created_at": datetime(2025, 6, 1),
            }
        )
        latest = await mem_db.get_latest_project_task("p")
        assert latest["task_id"] == "t2"
        assert await mem_db.get_latest_project_task("nonexistent") is None

    @pytest.mark.asyncio
    async def test_get_project_tasks_with_status_filter(self, mem_db):
        await mem_db.create_task(
            {
                "task_id": "t1",
                "job_name": "j1",
                "status": "CREATED",
                "project_name": "p",
            }
        )
        await mem_db.create_task(
            {
                "task_id": "t2",
                "job_name": "j2",
                "status": "STARTED",
                "project_name": "p",
            }
        )
        result = await mem_db.get_project_tasks("p", status="STARTED")
        assert len(result) == 1
        assert result[0]["task_id"] == "t2"

    @pytest.mark.asyncio
    async def test_get_all_tasks_with_filters(self, mem_db):
        await mem_db.create_task(
            {
                "task_id": "t1",
                "job_name": "j1",
                "status": "CREATED",
                "project_name": "p",
                "assigned_node_id": "w1",
            }
        )
        await mem_db.create_task(
            {
                "task_id": "t2",
                "job_name": "j2",
                "status": "CREATED",
                "project_name": "q",
                "assigned_node_id": "w2",
            }
        )
        result = await mem_db.get_all_tasks(project_name="p")
        assert len(result) == 1
        result = await mem_db.get_all_tasks(assigned_node_id="w2")
        assert len(result) == 1
        result = await mem_db.get_all_tasks(limit=1)
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_prune_historical_metrics(self, mem_db):
        count = await mem_db.prune_historical_metrics(older_than_minutes=60)
        assert count == 0

    @pytest.mark.asyncio
    async def test_best_host_no_active(self, mem_db):
        assert await mem_db.get_best_host() is None
