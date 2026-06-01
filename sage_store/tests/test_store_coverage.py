"""
Comprehensive tests to boost coverage across sage_store components:
- main.py: lifecycle, signal handling, cleanup/reconcile loops, azure mode
- service_discovery.py: registration, unregistration, IP detection
- storage.py: list_artifacts details, delete_artifact, cleanup_old_artifacts, get_artifact_path
- http_server.py: download, list, delete, manifest, health edge cases, CORS
- azure_storage.py: init variants, retry logic, upload_from_file, list, delete, reconcile errors
"""

import asyncio
import os
import time
from pathlib import Path
from unittest.mock import (
    AsyncMock,
    MagicMock,
    patch,
    mock_open,
    call,
)

import aiohttp
import pytest
from aiohttp import web

from sage_store.http_server import StoreHTTPServer
from sage_store.storage import StorageManager

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def storage(tmp_path):
    return StorageManager(base_path=str(tmp_path))


@pytest.fixture
def mock_storage():
    mock = MagicMock(spec=StorageManager)
    mock.base_path = "/tmp"
    return mock


@pytest.fixture
def app(mock_storage):
    server = StoreHTTPServer(mock_storage)
    return server.app


# ===========================================================================
# storage.py coverage
# ===========================================================================


class TestStorageListArtifacts:
    """Cover list_artifacts with include_details=True and sub_dir filtering."""

    @pytest.mark.asyncio
    async def test_list_artifacts_with_details(self, storage):
        await storage.save_artifact("a.txt", b"aaa")
        await storage.save_artifact("b.txt", b"bbbbb", sub_dir="proj")

        results = storage.list_artifacts(include_details=True)
        assert len(results) == 2
        for item in results:
            assert "name" in item
            assert "size" in item
            assert "modified" in item
        # Check sizes make sense
        names = {r["name"]: r for r in results}
        assert names["a.txt"]["size"] == 3

    @pytest.mark.asyncio
    async def test_list_artifacts_sub_dir_filter(self, storage):
        await storage.save_artifact("a.txt", b"aaa")
        await storage.save_artifact("b.txt", b"bbb", sub_dir="proj")

        results = storage.list_artifacts(sub_dir="proj")
        assert len(results) == 1
        assert "b.txt" in results[0]

    def test_list_artifacts_nonexistent_sub_dir(self, storage):
        results = storage.list_artifacts(sub_dir="nonexistent")
        assert results == []

    @pytest.mark.asyncio
    async def test_list_artifacts_details_oserror(self, storage):
        """Cover the OSError branch in list_artifacts with include_details."""
        await storage.save_artifact("x.txt", b"data")
        original_stat = Path.stat

        def broken_stat(self, *args, **kwargs):
            if "x.txt" in str(self):
                raise OSError("stat failed")
            return original_stat(self, *args, **kwargs)

        with patch.object(Path, "stat", broken_stat):
            results = storage.list_artifacts(include_details=True)
            assert len(results) == 1
            assert results[0]["size"] == 0
            assert results[0]["modified"] == 0


class TestStorageDeleteArtifact:
    @pytest.mark.asyncio
    async def test_delete_existing(self, storage):
        await storage.save_artifact("del.txt", b"bye")
        assert storage.delete_artifact("del.txt") is True
        assert not (storage.base_path / "del.txt").exists()

    def test_delete_nonexistent(self, storage):
        assert storage.delete_artifact("no_such_file.txt") is False

    def test_delete_traversal_attack(self, storage):
        assert storage.delete_artifact("../etc/passwd") is False

    def test_delete_absolute_path(self, storage):
        assert storage.delete_artifact("/etc/passwd") is False


class TestStorageGetArtifactPath:
    @pytest.mark.asyncio
    async def test_get_existing(self, storage):
        await storage.save_artifact("exists.txt", b"hi", sub_dir="sub")
        path = storage.get_artifact_path("sub/exists.txt")
        assert path is not None
        assert path.exists()

    def test_get_traversal(self, storage):
        assert storage.get_artifact_path("../../etc/passwd") is None

    def test_get_absolute(self, storage):
        assert storage.get_artifact_path("/etc/passwd") is None

    def test_get_missing(self, storage):
        assert storage.get_artifact_path("nope.txt") is None


class TestStorageCleanup:
    @pytest.mark.asyncio
    async def test_cleanup_old_artifacts(self, storage):
        # Create a file and backdate its mtime
        await storage.save_artifact("old.txt", b"old", sub_dir="proj")
        old_file = storage.base_path / "proj" / "old.txt"
        old_time = time.time() - (60 * 86400)  # 60 days ago
        os.utime(old_file, (old_time, old_time))

        # Create a recent file
        await storage.save_artifact("new.txt", b"new")

        deleted = storage.cleanup_old_artifacts(30)
        assert deleted == 1
        assert not old_file.exists()
        assert (storage.base_path / "new.txt").exists()

    def test_cleanup_zero_retention(self, storage):
        assert storage.cleanup_old_artifacts(0) == 0

    def test_cleanup_negative_retention(self, storage):
        assert storage.cleanup_old_artifacts(-5) == 0

    @pytest.mark.asyncio
    async def test_cleanup_removes_empty_dirs(self, storage):
        await storage.save_artifact("f.txt", b"data", sub_dir="empty_soon")
        old_file = storage.base_path / "empty_soon" / "f.txt"
        old_time = time.time() - (60 * 86400)
        os.utime(old_file, (old_time, old_time))

        storage.cleanup_old_artifacts(30)
        # The empty_soon directory should have been removed
        assert not (storage.base_path / "empty_soon").exists()

    @pytest.mark.asyncio
    async def test_cleanup_oserror(self, storage):
        await storage.save_artifact("f.txt", b"data")
        with patch("os.path.getmtime", side_effect=OSError("mtime fail")):
            deleted = storage.cleanup_old_artifacts(1)
            assert deleted == 0

    def test_cleanup_walk_exception(self, storage):
        with patch("os.walk", side_effect=Exception("walk fail")):
            deleted = storage.cleanup_old_artifacts(30)
            assert deleted == 0


class TestStorageStreamArtifact:
    @pytest.mark.asyncio
    async def test_stream_artifact(self, storage):
        async def gen():
            yield b"chunk1"
            yield b"chunk2"

        rel = await storage.stream_artifact("streamed.txt", gen(), sub_dir="s")
        assert rel == "s/streamed.txt"
        assert (
            storage.base_path / "s" / "streamed.txt"
        ).read_bytes() == b"chunk1chunk2"


# ===========================================================================
# http_server.py coverage
# ===========================================================================


class TestHTTPDownload:
    @pytest.mark.asyncio
    async def test_download_not_found(self, aiohttp_client, app, mock_storage):
        mock_storage.get_artifact_path.return_value = None
        client = await aiohttp_client(app)
        resp = await client.get("/artifact/download/missing.txt")
        assert resp.status == 404
        data = await resp.json()
        assert data["status"] == "error"

    @pytest.mark.asyncio
    async def test_download_no_path(self, aiohttp_client, app, mock_storage):
        """Download with empty path."""
        mock_storage.get_artifact_path.return_value = None
        client = await aiohttp_client(app)
        # The route requires a path match, so use the legacy route with a space
        resp = await client.get("/artifacts/download/")
        # Empty path triggers 400 or 404 depending on routing
        assert resp.status in (400, 404)

    @pytest.mark.asyncio
    async def test_download_success(self, aiohttp_client, app, mock_storage, tmp_path):
        f = tmp_path / "dl.txt"
        f.write_bytes(b"download content")
        mock_storage.get_artifact_path.return_value = f
        client = await aiohttp_client(app)
        resp = await client.get("/artifact/download/dl.txt")
        assert resp.status == 200
        assert await resp.read() == b"download content"


class TestHTTPList:
    @pytest.mark.asyncio
    async def test_list_with_prefix(self, aiohttp_client, app, mock_storage):
        mock_storage.list_artifacts.return_value = [
            {"name": "proj/f.txt", "size": 10, "modified": 1000}
        ]
        client = await aiohttp_client(app)
        resp = await client.get("/artifact/list?prefix=proj")
        assert resp.status == 200
        data = await resp.json()
        assert data["count"] == 1
        mock_storage.list_artifacts.assert_called_with(
            "proj", include_details=True, limit=1000
        )

    @pytest.mark.asyncio
    async def test_list_with_sub_dir(self, aiohttp_client, app, mock_storage):
        mock_storage.list_artifacts.return_value = []
        client = await aiohttp_client(app)
        resp = await client.get("/artifact/list?sub_dir=mydir")
        assert resp.status == 200
        data = await resp.json()
        assert data["count"] == 0
        mock_storage.list_artifacts.assert_called_with(
            "mydir", include_details=True, limit=1000
        )


class TestHTTPManifest:
    @pytest.mark.asyncio
    async def test_manifest_not_found(self, aiohttp_client, app, mock_storage):
        mock_storage.get_artifact_path.return_value = None
        client = await aiohttp_client(app)
        resp = await client.get("/artifact/manifest/missing.bin")
        assert resp.status == 404

    @pytest.mark.asyncio
    async def test_manifest_error(self, aiohttp_client, app, mock_storage, tmp_path):
        f = tmp_path / "bad.bin"
        f.write_bytes(b"data")
        mock_storage.get_artifact_path.return_value = f
        client = await aiohttp_client(app)
        with patch("sage_store.http_server.StoreHTTPServer.handle_manifest") as hm:
            # Let the real handler run but mock the inner import
            pass
        # Actually test the error branch by patching the import
        with patch.dict(
            "sys.modules",
            {
                "sage_api.utils": MagicMock(
                    get_artifact_manifest=MagicMock(side_effect=Exception("hash fail"))
                )
            },
        ):
            resp = await client.get("/artifact/manifest/bad.bin")
            assert resp.status == 500


class TestHTTPLogEndpoints:
    @pytest.mark.asyncio
    async def test_log_append_empty(self, aiohttp_client, app, mock_storage):
        client = await aiohttp_client(app)
        resp = await client.post("/log/task-1/append", data="")
        assert resp.status == 400
        data = await resp.json()
        assert data["status"] == "error"

    @pytest.mark.asyncio
    async def test_log_get_not_found(self, aiohttp_client, app, mock_storage):
        mock_storage.get_log_path.return_value = None
        client = await aiohttp_client(app)
        resp = await client.get("/log/task-missing")
        assert resp.status == 404


class TestHTTPHealth:
    @pytest.mark.asyncio
    async def test_health_warning(self, aiohttp_client, app, mock_storage):
        mock_storage.list_artifacts.return_value = []
        with patch("shutil.disk_usage") as md:
            md.return_value = MagicMock(total=1000, free=80, used=920)
            client = await aiohttp_client(app)
            resp = await client.get("/health")
            data = await resp.json()
            assert data["status"] == "warning"

    @pytest.mark.asyncio
    async def test_health_critical(self, aiohttp_client, app, mock_storage):
        mock_storage.list_artifacts.return_value = []
        with patch("shutil.disk_usage") as md:
            md.return_value = MagicMock(total=1000, free=30, used=970)
            client = await aiohttp_client(app)
            resp = await client.get("/health")
            data = await resp.json()
            assert data["status"] == "critical"

    @pytest.mark.asyncio
    async def test_health_error(self, aiohttp_client, app, mock_storage):
        with patch("shutil.disk_usage", side_effect=Exception("disk fail")):
            client = await aiohttp_client(app)
            resp = await client.get("/health")
            assert resp.status == 500
            data = await resp.json()
            assert data["status"] == "error"

    @pytest.mark.asyncio
    async def test_health_azure_region(self, aiohttp_client, mock_storage):
        mock_storage.azure_region = "westus2"
        mock_storage.list_artifacts.return_value = []
        server = StoreHTTPServer(mock_storage)
        with patch("shutil.disk_usage") as md:
            md.return_value = MagicMock(total=1000, free=500, used=500)
            client = await aiohttp_client(server.app)
            resp = await client.get("/health")
            data = await resp.json()
            assert data["azure_region"] == "westus2"


class TestHTTPCors:
    @pytest.mark.asyncio
    async def test_options_cors(self, aiohttp_client, app):
        client = await aiohttp_client(app)
        resp = await client.options("/health")
        assert resp.status == 200
        assert resp.headers.get("Access-Control-Allow-Origin") == "*"

    @pytest.mark.asyncio
    async def test_cors_on_get(self, aiohttp_client, app, mock_storage):
        mock_storage.list_artifacts.return_value = []
        with patch("shutil.disk_usage") as md:
            md.return_value = MagicMock(total=1000, free=500, used=500)
            client = await aiohttp_client(app)
            resp = await client.get("/health")
            assert resp.headers.get("Access-Control-Allow-Origin") == "*"


class TestHTTPUploadEdgeCases:
    @pytest.mark.asyncio
    async def test_upload_with_sub_dir_query_param(
        self, aiohttp_client, app, mock_storage
    ):
        mock_storage.prepare_save_path.return_value = (
            Path("/tmp/proj/test.txt"),
            "proj/test.txt",
        )
        client = await aiohttp_client(app)
        data = aiohttp.FormData()
        data.add_field("file", b"content", filename="test.txt")
        resp = await client.post("/artifact/upload?sub_dir=proj", data=data)
        assert resp.status == 200
        res_json = await resp.json()
        assert res_json["status"] == "ok"

    @pytest.mark.asyncio
    async def test_upload_no_filename(self, aiohttp_client, app, mock_storage):
        """Upload with file field but no filename triggers an error."""
        client = await aiohttp_client(app)
        data = aiohttp.FormData()
        data.add_field("file", b"content")  # no filename
        resp = await client.post("/artifact/upload", data=data)
        # Server may return 400 or 500 depending on how aiohttp handles missing filename
        assert resp.status in (400, 500)

    @pytest.mark.asyncio
    async def test_upload_stream_error(
        self, aiohttp_client, app, mock_storage, tmp_path
    ):
        mock_storage.prepare_save_path.return_value = (
            Path(str(tmp_path / "fail.txt")),
            "fail.txt",
        )
        mock_storage.stream_artifact = AsyncMock(side_effect=IOError("write fail"))
        mock_storage.base_path = tmp_path
        client = await aiohttp_client(app)
        data = aiohttp.FormData()
        data.add_field("file", b"content", filename="fail.txt")
        resp = await client.post("/artifact/upload", data=data)
        assert resp.status == 500


# ===========================================================================
# service_discovery.py coverage
# ===========================================================================


class TestServiceDiscovery:
    def test_get_ip_address_with_env(self):
        from sage_store.service_discovery import get_ip_address

        with patch.dict(os.environ, {"ADVERTISE_IP": "10.0.0.1"}):
            assert get_ip_address() == "10.0.0.1"

    def test_get_ip_address_socket(self):
        from sage_store.service_discovery import get_ip_address

        with patch.dict(os.environ, {}, clear=True):
            # Remove ADVERTISE_IP if set
            os.environ.pop("ADVERTISE_IP", None)
            mock_sock = MagicMock()
            mock_sock.getsockname.return_value = ("192.168.1.100", 0)
            with patch("socket.socket", return_value=mock_sock):
                ip = get_ip_address()
                assert ip == "192.168.1.100"
                mock_sock.connect.assert_called_once_with(("8.8.8.8", 80))
                mock_sock.close.assert_called_once()

    def test_get_ip_address_failure(self):
        from sage_store.service_discovery import get_ip_address

        with patch.dict(os.environ, {}, clear=True):
            os.environ.pop("ADVERTISE_IP", None)
            with patch("socket.socket", side_effect=OSError("no network")):
                assert get_ip_address() is None

    @pytest.mark.asyncio
    async def test_register_service_success(self):
        from sage_store.service_discovery import StoreServiceDiscovery

        discovery = StoreServiceDiscovery(port=54322)
        mock_zc = MagicMock()
        mock_zc.async_register_service = AsyncMock()

        with (
            patch(
                "sage_store.service_discovery.get_ip_address", return_value="10.0.0.1"
            ),
            patch("sage_store.service_discovery.AsyncZeroconf", return_value=mock_zc),
        ):
            await discovery.register_service()
            assert discovery.zeroconf is mock_zc
            assert discovery.service_info is not None
            mock_zc.async_register_service.assert_called_once()

    @pytest.mark.asyncio
    async def test_register_service_no_ip(self):
        from sage_store.service_discovery import StoreServiceDiscovery

        discovery = StoreServiceDiscovery(port=54322)
        with patch("sage_store.service_discovery.get_ip_address", return_value=None):
            await discovery.register_service()
            assert discovery.zeroconf is None

    @pytest.mark.asyncio
    async def test_register_service_error(self):
        from sage_store.service_discovery import StoreServiceDiscovery

        discovery = StoreServiceDiscovery(port=54322)
        mock_zc = MagicMock()
        mock_zc.async_register_service = AsyncMock(side_effect=Exception("zc fail"))
        mock_zc.async_close = AsyncMock()

        with (
            patch(
                "sage_store.service_discovery.get_ip_address", return_value="10.0.0.1"
            ),
            patch("sage_store.service_discovery.AsyncZeroconf", return_value=mock_zc),
        ):
            await discovery.register_service()
            assert discovery.zeroconf is None
            mock_zc.async_close.assert_called_once()

    @pytest.mark.asyncio
    async def test_unregister_service(self):
        from sage_store.service_discovery import StoreServiceDiscovery

        discovery = StoreServiceDiscovery(port=54322)
        mock_zc = MagicMock()
        mock_zc.async_unregister_service = AsyncMock()
        mock_zc.async_close = AsyncMock()
        discovery.zeroconf = mock_zc
        discovery.service_info = MagicMock()

        await discovery.unregister_service()
        mock_zc.async_unregister_service.assert_called_once()
        mock_zc.async_close.assert_called_once()
        assert discovery.zeroconf is None

    @pytest.mark.asyncio
    async def test_unregister_service_noop(self):
        from sage_store.service_discovery import StoreServiceDiscovery

        discovery = StoreServiceDiscovery(port=54322)
        # No zeroconf set, should be a no-op
        await discovery.unregister_service()


# ===========================================================================
# main.py coverage
# ===========================================================================


class TestMainEntryPoint:
    @pytest.mark.asyncio
    async def test_main_default_args(self):
        """Test main() starts and stops with default arguments (non-azure mode)."""
        from sage_store.main import main

        mock_server = MagicMock()
        mock_server.start = AsyncMock()
        mock_server.stop = AsyncMock()
        mock_server.host = "0.0.0.0"
        mock_server.port = 54322

        mock_discovery = MagicMock()
        mock_discovery.register_service = AsyncMock()
        mock_discovery.unregister_service = AsyncMock()

        with (
            patch("sys.argv", ["sage-store"]),
            patch("sage_store.main.StoreHTTPServer", return_value=mock_server),
            patch("sage_store.main.StoreServiceDiscovery", return_value=mock_discovery),
            patch("sage_store.main.StorageManager") as mock_sm_cls,
        ):
            mock_sm = MagicMock()
            mock_sm.base_path = "/tmp/artifacts"
            mock_sm.cleanup_old_artifacts = MagicMock()
            mock_sm_cls.return_value = mock_sm

            # Make stop_event.wait() finish quickly by injecting signal
            original_main = main

            async def run_main():
                # Start main in a task
                task = asyncio.create_task(original_main())
                # Give it time to start
                await asyncio.sleep(0.1)
                # Cancel to simulate shutdown
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

            await run_main()
            mock_server.start.assert_called_once()
            mock_discovery.register_service.assert_called_once()

    @pytest.mark.asyncio
    async def test_main_with_log_file(self, tmp_path):
        """Test main() with --log-file option."""
        from sage_store.main import main

        log_file = str(tmp_path / "test.log")

        mock_server = MagicMock()
        mock_server.start = AsyncMock()
        mock_server.stop = AsyncMock()
        mock_server.host = "0.0.0.0"
        mock_server.port = 54322

        mock_discovery = MagicMock()
        mock_discovery.register_service = AsyncMock()
        mock_discovery.unregister_service = AsyncMock()

        with (
            patch(
                "sys.argv",
                ["sage-store", "--log-file", log_file, "--log-level", "DEBUG"],
            ),
            patch("sage_store.main.StoreHTTPServer", return_value=mock_server),
            patch("sage_store.main.StoreServiceDiscovery", return_value=mock_discovery),
            patch("sage_store.main.StorageManager") as mock_sm_cls,
        ):
            mock_sm = MagicMock()
            mock_sm.base_path = "/tmp/artifacts"
            mock_sm.cleanup_old_artifacts = MagicMock()
            mock_sm_cls.return_value = mock_sm

            task = asyncio.create_task(main())
            await asyncio.sleep(0.1)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    @pytest.mark.asyncio
    async def test_main_azure_mode_missing_creds(self):
        """Test main() in azure mode with missing credentials."""
        from sage_store.main import main

        with (
            patch("sys.argv", ["sage-store", "--azure"]),
            patch("sage_store.azure_storage.load_protected_src", return_value={}),
        ):
            # Should return early due to missing creds
            await main()

    @pytest.mark.asyncio
    async def test_main_azure_mode_with_conn_string(self):
        """Test main() in azure mode with connection string."""
        from sage_store.main import main

        mock_server = MagicMock()
        mock_server.start = AsyncMock()
        mock_server.stop = AsyncMock()
        mock_server.host = "0.0.0.0"
        mock_server.port = 54322

        mock_discovery = MagicMock()
        mock_discovery.register_service = AsyncMock()
        mock_discovery.unregister_service = AsyncMock()

        mock_azure_mgr = MagicMock()
        mock_azure_mgr.base_path = "/tmp/cache"
        mock_azure_mgr.cleanup_old_artifacts = MagicMock()
        mock_azure_mgr.reconcile_with_azure = MagicMock()

        with (
            patch("sys.argv", ["sage-store", "--azure", "--azure-container", "test"]),
            patch(
                "sage_store.azure_storage.load_protected_src",
                return_value={"AZURE_STORE_CONN_STRING": "fake-conn-string"},
            ),
            patch(
                "sage_store.azure_storage.AzureBlobStorageManager",
                return_value=mock_azure_mgr,
            ),
            patch("sage_store.main.StoreHTTPServer", return_value=mock_server),
            patch("sage_store.main.StoreServiceDiscovery", return_value=mock_discovery),
        ):
            task = asyncio.create_task(main())
            await asyncio.sleep(0.1)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    @pytest.mark.asyncio
    async def test_main_server_start_failure(self):
        """Test main() when server.start() raises."""
        from sage_store.main import main

        mock_server = MagicMock()
        mock_server.start = AsyncMock(side_effect=Exception("bind fail"))
        mock_server.stop = AsyncMock()

        mock_discovery = MagicMock()
        mock_discovery.register_service = AsyncMock()
        mock_discovery.unregister_service = AsyncMock()

        with (
            patch("sys.argv", ["sage-store"]),
            patch("sage_store.main.StoreHTTPServer", return_value=mock_server),
            patch("sage_store.main.StoreServiceDiscovery", return_value=mock_discovery),
            patch("sage_store.main.StorageManager") as mock_sm_cls,
        ):
            mock_sm = MagicMock()
            mock_sm.base_path = "/tmp"
            mock_sm.cleanup_old_artifacts = MagicMock()
            mock_sm_cls.return_value = mock_sm

            await main()
            mock_server.stop.assert_called_once()
            mock_discovery.unregister_service.assert_called_once()


# ===========================================================================
# azure_storage.py coverage
# ===========================================================================


class TestLoadProtectedSrc:
    def test_load_existing_file(self, tmp_path):
        from sage_store.azure_storage import load_protected_src

        src = tmp_path / "creds.src"
        src.write_text(
            "# comment\n"
            "AZURE_STORE_CONN_STRING=conn_val\n"
            "AZURE_STORE_ACCT_NAME=acct\n"
            "\n"
            "AZURE_STORE_ACCESS_KEY=key123\n"
        )
        config = load_protected_src(str(src))
        assert config["AZURE_STORE_CONN_STRING"] == "conn_val"
        assert config["AZURE_STORE_ACCT_NAME"] == "acct"
        assert config["AZURE_STORE_ACCESS_KEY"] == "key123"

    def test_load_missing_file(self):
        from sage_store.azure_storage import load_protected_src

        config = load_protected_src("/nonexistent/path/creds.src")
        assert config == {}


class TestAzureBlobStorageManager:
    @pytest.fixture
    def mock_azure_env(self, tmp_path):
        with patch("sage_store.azure_storage.BlobServiceClient") as mock_client:
            mock_container = MagicMock()
            mock_container.exists.return_value = True
            mock_client.from_connection_string.return_value.get_container_client.return_value = (
                mock_container
            )
            yield mock_client, mock_container, tmp_path

    def _make_manager(self, mock_azure_env, **kwargs):
        from sage_store.azure_storage import AzureBlobStorageManager

        _, _, tmp_path = mock_azure_env
        defaults = dict(
            connection_string="fake-conn",
            container_name="test",
            local_cache_path=str(tmp_path / "cache"),
        )
        defaults.update(kwargs)
        return AzureBlobStorageManager(**defaults)

    def test_init_with_conn_string(self, mock_azure_env):
        manager = self._make_manager(mock_azure_env)
        assert manager.container_name == "test"

    def test_init_creates_container(self, tmp_path):
        from sage_store.azure_storage import AzureBlobStorageManager

        with patch("sage_store.azure_storage.BlobServiceClient") as mock_client:
            mock_container = MagicMock()
            mock_container.exists.return_value = False  # container doesn't exist
            mock_client.from_connection_string.return_value.get_container_client.return_value = (
                mock_container
            )
            AzureBlobStorageManager(
                connection_string="fake",
                container_name="new-container",
                local_cache_path=str(tmp_path / "cache"),
            )
            mock_container.create_container.assert_called_once()

    def test_init_with_account_key(self, tmp_path):
        from sage_store.azure_storage import AzureBlobStorageManager

        with patch("sage_store.azure_storage.BlobServiceClient") as mock_client:
            mock_container = MagicMock()
            mock_container.exists.return_value = True
            mock_client.return_value.get_container_client.return_value = mock_container

            manager = AzureBlobStorageManager(
                connection_string="",
                container_name="test",
                local_cache_path=str(tmp_path / "cache"),
                account_name="myacct",
                access_key="mykey",
            )
            mock_client.assert_called_with(
                "https://myacct.blob.core.windows.net", credential="mykey"
            )

    def test_init_no_credentials(self, tmp_path):
        from sage_store.azure_storage import AzureBlobStorageManager

        with patch("sage_store.azure_storage.BlobServiceClient"):
            with pytest.raises(ValueError, match="Either connection_string"):
                AzureBlobStorageManager(
                    connection_string="",
                    container_name="test",
                    local_cache_path=str(tmp_path / "cache"),
                )

    def test_upload_from_file(self, mock_azure_env):
        _, mock_container, tmp_path = mock_azure_env
        manager = self._make_manager(mock_azure_env)

        local_file = tmp_path / "upload.bin"
        local_file.write_bytes(b"binary data")

        mock_blob = MagicMock()
        mock_container.get_blob_client.return_value = mock_blob

        result = manager.upload_from_file(local_file, "upload.bin")
        assert result is True
        mock_blob.upload_blob.assert_called_once()

    def test_upload_from_file_failure(self, mock_azure_env):
        from azure.core.exceptions import AzureError

        _, mock_container, tmp_path = mock_azure_env
        manager = self._make_manager(mock_azure_env)

        local_file = tmp_path / "upload.bin"
        local_file.write_bytes(b"data")

        mock_blob = MagicMock()
        mock_blob.upload_blob.side_effect = AzureError("upload failed")
        mock_container.get_blob_client.return_value = mock_blob

        result = manager.upload_from_file(local_file, "upload.bin")
        assert result is False

    def test_list_artifacts(self, mock_azure_env):
        _, mock_container, _ = mock_azure_env
        manager = self._make_manager(mock_azure_env)

        blob1 = MagicMock()
        blob1.name = "f1.txt"
        blob2 = MagicMock()
        blob2.name = "sub/f2.txt"
        mock_container.list_blobs.return_value = [blob1, blob2]

        result = manager.list_artifacts()
        assert result == ["f1.txt", "sub/f2.txt"]
        mock_container.list_blobs.assert_called_with(name_starts_with=None)

    def test_list_artifacts_with_sub_dir(self, mock_azure_env):
        _, mock_container, _ = mock_azure_env
        manager = self._make_manager(mock_azure_env)
        mock_container.list_blobs.return_value = []

        manager.list_artifacts(sub_dir="proj")
        mock_container.list_blobs.assert_called_with(name_starts_with="proj/")

    def test_list_artifacts_with_details_and_limit(self, mock_azure_env):
        _, mock_container, _ = mock_azure_env
        manager = self._make_manager(mock_azure_env)

        blob1 = MagicMock()
        blob1.name = "f1.txt"
        blob1.size = 10
        blob1.last_modified = 1000
        blob2 = MagicMock()
        blob2.name = "f2.txt"
        blob2.size = 20
        blob2.last_modified = 2000
        mock_container.list_blobs.return_value = [blob1, blob2]

        result = manager.list_artifacts(include_details=True, limit=1)
        assert result == [{"name": "f1.txt", "size": 10, "modified": 1000}]

    def test_list_artifacts_azure_error(self, mock_azure_env):
        from azure.core.exceptions import AzureError

        _, mock_container, _ = mock_azure_env
        manager = self._make_manager(mock_azure_env)
        mock_container.list_blobs.side_effect = AzureError("list fail")

        result = manager.list_artifacts()
        assert result == []

    def test_delete_artifact(self, mock_azure_env):
        _, mock_container, tmp_path = mock_azure_env
        manager = self._make_manager(mock_azure_env)

        mock_blob = MagicMock()
        mock_container.get_blob_client.return_value = mock_blob

        result = manager.delete_artifact("some/file.txt")
        assert result is True
        mock_blob.delete_blob.assert_called_once()

    def test_delete_artifact_not_found(self, mock_azure_env):
        from azure.core.exceptions import ResourceNotFoundError

        _, mock_container, _ = mock_azure_env
        manager = self._make_manager(mock_azure_env)

        mock_blob = MagicMock()
        mock_blob.delete_blob.side_effect = ResourceNotFoundError("not found")
        mock_container.get_blob_client.return_value = mock_blob

        result = manager.delete_artifact("gone.txt")
        assert result is True  # ResourceNotFoundError is swallowed

    def test_delete_artifact_azure_error(self, mock_azure_env):
        from azure.core.exceptions import AzureError

        _, mock_container, _ = mock_azure_env
        manager = self._make_manager(mock_azure_env)

        mock_blob = MagicMock()
        mock_blob.delete_blob.side_effect = AzureError("delete fail")
        mock_container.get_blob_client.return_value = mock_blob

        result = manager.delete_artifact("err.txt")
        assert result is False

    def test_get_artifact_path_traversal(self, mock_azure_env):
        manager = self._make_manager(mock_azure_env)
        assert manager.get_artifact_path("../etc/passwd") is None

    def test_get_artifact_path_absolute(self, mock_azure_env):
        manager = self._make_manager(mock_azure_env)
        assert manager.get_artifact_path("/etc/passwd") is None

    def test_get_artifact_path_cache_hit(self, mock_azure_env):
        _, _, tmp_path = mock_azure_env
        manager = self._make_manager(mock_azure_env)

        # Place file in local cache
        cache_dir = manager.local_cache.base_path
        sub = cache_dir / "proj"
        sub.mkdir(parents=True, exist_ok=True)
        (sub / "cached.txt").write_bytes(b"cached")

        result = manager.get_artifact_path("proj/cached.txt")
        assert result is not None
        assert result.exists()

    def test_get_artifact_path_cache_miss_azure_fetch(self, mock_azure_env):
        _, mock_container, _ = mock_azure_env
        manager = self._make_manager(mock_azure_env)

        mock_blob = MagicMock()
        mock_download = MagicMock()
        mock_download.readall.return_value = b"from azure"
        mock_blob.download_blob.return_value = mock_download
        mock_container.get_blob_client.return_value = mock_blob

        result = manager.get_artifact_path("remote.txt")
        assert result is not None
        assert result.read_bytes() == b"from azure"

    def test_get_artifact_path_not_found_anywhere(self, mock_azure_env):
        from azure.core.exceptions import ResourceNotFoundError

        _, mock_container, _ = mock_azure_env
        manager = self._make_manager(mock_azure_env)

        mock_blob = MagicMock()
        mock_blob.download_blob.side_effect = ResourceNotFoundError("nope")
        mock_container.get_blob_client.return_value = mock_blob

        result = manager.get_artifact_path("nowhere.txt")
        assert result is None

    def test_get_artifact_path_azure_error(self, mock_azure_env):
        from azure.core.exceptions import AzureError

        _, mock_container, _ = mock_azure_env
        manager = self._make_manager(mock_azure_env)

        mock_blob = MagicMock()
        mock_blob.download_blob.side_effect = AzureError("network fail")
        mock_container.get_blob_client.return_value = mock_blob

        result = manager.get_artifact_path("fail.txt")
        assert result is None

    @pytest.mark.asyncio
    async def test_append_log(self, mock_azure_env):
        manager = self._make_manager(mock_azure_env)
        await manager.append_log("task-1", "log line\n")
        log_path = manager.get_log_path("task-1")
        assert log_path is not None
        assert log_path.read_text() == "log line\n"

    def test_get_log_path_missing(self, mock_azure_env):
        manager = self._make_manager(mock_azure_env)
        assert manager.get_log_path("nonexistent") is None

    def test_cleanup_old_artifacts(self, mock_azure_env):
        manager = self._make_manager(mock_azure_env)
        # Just delegates to local_cache, ensure it doesn't error
        result = manager.cleanup_old_artifacts(30)
        assert result == 0

    @pytest.mark.asyncio
    async def test_save_artifact_no_subdir(self, mock_azure_env):
        _, mock_container, _ = mock_azure_env
        manager = self._make_manager(mock_azure_env)
        mock_blob = MagicMock()
        mock_container.get_blob_client.return_value = mock_blob

        result = await manager.save_artifact("root.txt", b"data")
        assert result == "root.txt"
        mock_container.get_blob_client.assert_called_with("root.txt")

    @pytest.mark.asyncio
    async def test_save_artifact_azure_error(self, mock_azure_env):
        from azure.core.exceptions import AzureError

        _, mock_container, _ = mock_azure_env
        manager = self._make_manager(mock_azure_env)
        mock_blob = MagicMock()
        mock_blob.upload_blob.side_effect = AzureError("upload fail")
        mock_container.get_blob_client.return_value = mock_blob

        with pytest.raises(AzureError):
            await manager.save_artifact("fail.txt", b"data")

    def test_prepare_save_path(self, mock_azure_env):
        manager = self._make_manager(mock_azure_env)
        path, rel = manager.prepare_save_path("test.bin", "sub")
        assert "sub" in str(path)
        assert "test.bin" in rel


class TestAzureRetryLogic:
    def test_retry_success_on_second_attempt(self, tmp_path):
        from azure.core.exceptions import AzureError
        from sage_store.azure_storage import AzureBlobStorageManager

        with patch("sage_store.azure_storage.BlobServiceClient") as mock_client:
            mock_container = MagicMock()
            mock_container.exists.return_value = True
            mock_client.from_connection_string.return_value.get_container_client.return_value = (
                mock_container
            )

            manager = AzureBlobStorageManager(
                connection_string="fake",
                container_name="test",
                local_cache_path=str(tmp_path / "cache"),
            )

            call_count = 0

            def flaky_op():
                nonlocal call_count
                call_count += 1
                if call_count < 2:
                    raise AzureError("transient")
                return "success"

            with patch("time.sleep"):  # skip actual delays
                result = manager._execute_with_retry(flaky_op)
                assert result == "success"
                assert call_count == 2

    def test_retry_resource_not_found_no_retry(self, tmp_path):
        from azure.core.exceptions import ResourceNotFoundError
        from sage_store.azure_storage import AzureBlobStorageManager

        with patch("sage_store.azure_storage.BlobServiceClient") as mock_client:
            mock_container = MagicMock()
            mock_container.exists.return_value = True
            mock_client.from_connection_string.return_value.get_container_client.return_value = (
                mock_container
            )

            manager = AzureBlobStorageManager(
                connection_string="fake",
                container_name="test",
                local_cache_path=str(tmp_path / "cache"),
            )

            def not_found_op():
                raise ResourceNotFoundError("gone")

            with pytest.raises(ResourceNotFoundError):
                manager._execute_with_retry(not_found_op)

    def test_retry_exhausted(self, tmp_path):
        from azure.core.exceptions import AzureError
        from sage_store.azure_storage import AzureBlobStorageManager

        with patch("sage_store.azure_storage.BlobServiceClient") as mock_client:
            mock_container = MagicMock()
            mock_container.exists.return_value = True
            mock_client.from_connection_string.return_value.get_container_client.return_value = (
                mock_container
            )

            manager = AzureBlobStorageManager(
                connection_string="fake",
                container_name="test",
                local_cache_path=str(tmp_path / "cache"),
            )

            def always_fail():
                raise AzureError("permanent")

            with patch("time.sleep"):
                with pytest.raises(AzureError):
                    manager._execute_with_retry(always_fail)


class TestReconcileEdgeCases:
    @pytest.fixture
    def azure_manager(self, tmp_path):
        with patch("sage_store.azure_storage.BlobServiceClient") as mock_client:
            mock_container = MagicMock()
            mock_container.exists.return_value = True
            mock_client.from_connection_string.return_value.get_container_client.return_value = (
                mock_container
            )

            from sage_store.azure_storage import AzureBlobStorageManager

            manager = AzureBlobStorageManager(
                connection_string="fake",
                container_name="test",
                local_cache_path=str(tmp_path / "cache"),
            )
            yield manager, mock_container, tmp_path

    def test_reconcile_upload_failure(self, azure_manager):
        manager, mock_container, tmp_path = azure_manager
        cache = manager.local_cache.base_path
        sub = cache / "proj"
        sub.mkdir(parents=True)
        (sub / "f.bin").write_bytes(b"data")

        mock_container.list_blobs.return_value = []

        mock_blob = MagicMock()
        mock_blob.upload_blob.side_effect = Exception("perm fail")
        mock_container.get_blob_client.return_value = mock_blob

        count = manager.reconcile_with_azure()
        assert count == 0

    def test_reconcile_list_blobs_error(self, azure_manager):
        """When list_artifacts raises a non-AzureError, reconcile returns 0."""
        manager, mock_container, tmp_path = azure_manager
        cache = manager.local_cache.base_path
        (cache / "f.bin").write_bytes(b"data")

        # Patch list_artifacts on the manager to raise a generic exception
        # (the real list_artifacts catches AzureError and returns [], so we
        # need to simulate a higher-level failure)
        manager.list_artifacts = MagicMock(side_effect=Exception("list fail"))

        count = manager.reconcile_with_azure()
        assert count == 0

    def test_reconcile_all_synced(self, azure_manager):
        manager, mock_container, _ = azure_manager
        cache = manager.local_cache.base_path
        (cache / "synced.bin").write_bytes(b"data")

        blob = MagicMock()
        blob.name = "synced.bin"
        mock_container.list_blobs.return_value = [blob]

        count = manager.reconcile_with_azure()
        assert count == 0
