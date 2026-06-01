"""
Shared utilities for the Sage Network.
Includes artifact chunking and hash verification for P2P transfers.
"""

import hashlib
from pathlib import Path
from typing import List, Dict, Any

CHUNK_SIZE = 1024 * 1024  # 1MB default chunk size


def chunk_file(file_path: Path, chunk_size: int = CHUNK_SIZE) -> List[str]:
    """
    Divide a file into chunks and calculate SHA256 hashes for each.

    Returns:
        List of hex-encoded SHA256 hashes.
    """
    hashes = []
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            hashes.append(hashlib.sha256(chunk).hexdigest())
    return hashes


def get_artifact_manifest(
    file_path: Path, chunk_size: int = CHUNK_SIZE
) -> Dict[str, Any]:
    """
    Generate a full manifest for an artifact.
    """
    if not file_path.exists():
        raise FileNotFoundError(f"Artifact not found: {file_path}")

    file_stat = file_path.stat()
    hashes = chunk_file(file_path, chunk_size)

    # Calculate whole file hash
    full_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            full_hash.update(chunk)

    return {
        "filename": file_path.name,
        "size": file_stat.st_size,
        "hash": full_hash.hexdigest(),
        "chunk_size": chunk_size,
        "chunk_count": len(hashes),
        "chunks": hashes,
    }


def verify_chunk(chunk_data: bytes, expected_hash: str) -> bool:
    """
    Verify if a chunk of data matches the expected SHA256 hash.
    """
    return hashlib.sha256(chunk_data).hexdigest() == expected_hash
