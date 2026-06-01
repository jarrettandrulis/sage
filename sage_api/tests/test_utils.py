import os
import hashlib
from pathlib import Path
import pytest
from sage_api.utils import chunk_file, get_artifact_manifest, verify_chunk


def test_chunk_file(tmp_path):
    # Create a 2.5MB file (3 chunks if 1MB each)
    test_file = tmp_path / "test.bin"
    chunk1 = os.urandom(1024 * 1024)
    chunk2 = os.urandom(1024 * 1024)
    chunk3 = os.urandom(512 * 1024)

    with open(test_file, "wb") as f:
        f.write(chunk1)
        f.write(chunk2)
        f.write(chunk3)

    hashes = chunk_file(test_file, chunk_size=1024 * 1024)

    assert len(hashes) == 3
    assert hashes[0] == hashlib.sha256(chunk1).hexdigest()
    assert hashes[1] == hashlib.sha256(chunk2).hexdigest()
    assert hashes[2] == hashlib.sha256(chunk3).hexdigest()


def test_artifact_manifest(tmp_path):
    test_file = tmp_path / "manifest_test.txt"
    test_file.write_text("hello sage network")

    manifest = get_artifact_manifest(test_file, chunk_size=10)

    assert manifest["filename"] == "manifest_test.txt"
    assert manifest["size"] == 18
    assert manifest["chunk_size"] == 10
    assert manifest["chunk_count"] == 2
    assert len(manifest["chunks"]) == 2


def test_verify_chunk():
    data = b"chunk-data"
    h = hashlib.sha256(data).hexdigest()
    assert verify_chunk(data, h) is True
    assert verify_chunk(data, "wrong-hash") is False
