"""
Shared helpers for artifact addressing and cache layout.
"""

import hashlib
import os
import re
from pathlib import Path
from typing import Optional


def strip_store_scheme(reference: str) -> str:
    """Normalize a store:// reference to a plain relative path."""
    if reference.startswith("store://"):
        return reference.replace("store://", "", 1)
    return reference


def normalize_download_reference(reference: str) -> str:
    """Strip Sage Store download prefixes and return a relative artifact path."""
    normalized = strip_store_scheme(reference).strip()
    for prefix in (
        "/artifacts/download/",
        "artifacts/download/",
        "/artifact/download/",
        "artifact/download/",
    ):
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix) :]
            break
    return normalized.lstrip("/")


def default_artifact_name(reference: str) -> str:
    candidate = normalize_download_reference(reference).split("?", 1)[0]
    name = os.path.basename(candidate) if candidate else ""
    return name or "artifact"


def cache_filename_for_artifact(reference: str, name: Optional[str] = None) -> str:
    display_name = os.path.basename(name or default_artifact_name(reference))
    base = Path(display_name)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", base.stem).strip(".-") or "artifact"
    suffix = "".join(base.suffixes)
    digest = hashlib.sha256(
        normalize_download_reference(reference).encode("utf-8")
    ).hexdigest()[:16]
    return f"{stem}-{digest}{suffix}"


def task_artifact_relative_path(reference: str, name: Optional[str] = None) -> Path:
    """Resolve an artifact mount path while preventing traversal."""
    raw = str(name or default_artifact_name(reference)).replace("\\", "/")
    candidate = Path(raw)
    clean_parts = [
        part
        for part in candidate.parts
        if part not in ("", ".", "..") and part != candidate.anchor
    ]
    if not clean_parts:
        return Path(default_artifact_name(reference))
    return Path(*clean_parts)
