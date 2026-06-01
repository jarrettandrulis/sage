"""
P2P Server and Client for Sagent - Artifact distribution between agents.
"""

import logging
from pathlib import Path
from aiohttp import web, ClientSession
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from .service_discovery import P2PDiscovery

logger = logging.getLogger("sagent.p2p")


class P2PServer:
    """
    Lightweight HTTP server to serve artifact chunks to peers.
    """

    def __init__(self, port: int, cache_dir: Path):
        self.port = port
        self.cache_dir = cache_dir
        self.app = web.Application()
        self._setup_routes()
        self.runner = None

    def _setup_routes(self):
        self.app.router.add_get(
            "/p2p/piece/{artifact_id}/{piece_index}", self.handle_get_piece
        )
        self.app.router.add_get("/health", self.handle_health)

    async def handle_health(self, request):
        return web.json_response({"status": "ok", "service": "sage-p2p"})

    async def handle_get_piece(self, request):
        artifact_id = request.match_info.get("artifact_id")
        try:
            piece_index = int(request.match_info.get("piece_index"))
        except ValueError:
            return web.Response(status=400, text="Invalid piece index")

        # Find the artifact in cache
        file_path = self.cache_dir / (artifact_id or "")

        if not file_path.exists() or not file_path.is_file():
            logger.warning(f"P2P request for unknown artifact: {artifact_id}")
            return web.Response(status=404, text="Artifact not found")

        # Read the specific chunk
        from sage_api.utils import CHUNK_SIZE

        try:
            with open(file_path, "rb") as f:
                f.seek(piece_index * CHUNK_SIZE)
                chunk_data = f.read(CHUNK_SIZE)

            if not chunk_data:
                return web.Response(status=404, text="Piece index out of range")

            return web.Response(
                body=chunk_data, content_type="application/octet-stream"
            )
        except Exception as e:
            logger.error(f"Error reading piece {piece_index} of {artifact_id}: {e}")
            return web.Response(status=500, text=str(e))

    async def start(self):
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "0.0.0.0", self.port)
        await site.start()
        logger.info(f"P2P Server listening on 0.0.0.0:{self.port}")

    async def stop(self):
        if self.runner:
            await self.runner.cleanup()
            logger.info("P2P Server stopped")


class P2PClient:
    """
    Client to download artifact pieces from peers.
    """

    def __init__(self, worker_id: str, discovery: "P2PDiscovery", server_url: str):
        self.worker_id = worker_id
        self.discovery = discovery
        self.server_url = server_url.rstrip("/")
        self.session: Optional[ClientSession] = None

    async def _get_session(self):
        if self.session is None or self.session.closed:
            self.session = ClientSession()
        return self.session

    async def download_piece(
        self, peer_ip: str, peer_port: int, artifact_id: str, piece_index: int
    ) -> Optional[bytes]:
        """Download a single piece from a peer."""
        session = await self._get_session()
        url = f"http://{peer_ip}:{peer_port}/p2p/piece/{artifact_id}/{piece_index}"
        try:
            async with session.get(url, timeout=10) as resp:
                if resp.status == 200:
                    return await resp.read()
        except Exception as e:
            logger.debug(f"Failed to download piece {piece_index} from {peer_ip}: {e}")
        return None

    async def download_artifact(
        self, artifact_id: str, manifest: dict, dest_path: Path
    ) -> bool:
        """
        Download a full artifact using P2P when possible.
        """
        logger.info(f"Starting P2P download for {artifact_id}")
        pieces = manifest["chunks"]
        piece_count = manifest["chunk_count"]

        # 1. Get peers from server
        try:
            import requests

            requests.get(f"{self.server_url}/swarm/{artifact_id}/peers")
        except Exception as e:
            logger.warning(f"Failed to get swarm peers for {artifact_id}: {e}")

        # 2. Download pieces
        downloaded_pieces = []

        for i in range(piece_count):
            expected_hash = pieces[i]

            # Try discovered peers first
            all_peers = await self.discovery.get_peers()

            piece_data = None
            for peer_id, peer_info in all_peers.items():
                if peer_id == self.worker_id:
                    continue
                piece_data = await self.download_piece(
                    peer_info["ip"], peer_info["port"], artifact_id, i
                )
                if piece_data:
                    from sage_api.utils import verify_chunk

                    if verify_chunk(piece_data, expected_hash):
                        logger.debug(f"Downloaded piece {i} from peer {peer_id}")
                        await self.announce_piece(artifact_id, i, "127.0.0.1", 54324)
                        break
                    else:
                        logger.warning(
                            f"Hash mismatch for piece {i} from peer {peer_id}"
                        )
                        piece_data = None

            if not piece_data:
                logger.debug(
                    f"Piece {i} not found in swarm, falling back to central store"
                )
                return False

            downloaded_pieces.append(piece_data)

        # 3. Assemble and save
        try:
            with open(dest_path, "wb") as f:
                for p in downloaded_pieces:
                    f.write(p)
            logger.info(f"Successfully assembled artifact {artifact_id} via P2P")
            return True
        except Exception as e:
            logger.error(f"Failed to save assembled artifact: {e}")
            return False

    async def announce_piece(
        self, artifact_id: str, piece_index: int, ip: str, port: int
    ):
        """Announce to server that we have a piece."""
        session = await self._get_session()
        url = f"{self.server_url}/swarm/announce"
        payload = {
            "artifact_id": artifact_id,
            "worker_id": self.worker_id,
            "piece_index": piece_index,
            "ip_address": ip,
            "port": port,
        }
        try:
            async with session.post(url, json=payload):
                pass
        except Exception:
            pass

    async def stop(self):
        if self.session:
            await self.session.close()
