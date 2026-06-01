"""Authenticated HTTP helper for the Sage CLI.

Wraps requests + httpx so every call out of sage_cli automatically picks
up the user's bearer token ($SAGE_AUTH_TOKEN or ~/.sage/auth.token) and
the cluster CA bundle (~/.sage/ca.pem), without each call site having
to remember.

Usage:
    from sage_cli._http import session  # process-wide cached session

    r = session().get(url, ...)
    r = session().post(url, json=...)
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional, Union

import httpx
import requests

SAGE_CONFIG_DIR = Path.home() / ".sage"
CA_BUNDLE_PATH = SAGE_CONFIG_DIR / "ca.pem"
AUTH_TOKEN_PATH = SAGE_CONFIG_DIR / "auth.token"

_session: Optional[requests.Session] = None


def load_auth_token() -> Optional[str]:
    """Resolve bearer token: env > ~/.sage/auth.token > None."""
    env = os.environ.get("SAGE_AUTH_TOKEN")
    if env:
        return env.strip() or None
    if AUTH_TOKEN_PATH.is_file():
        try:
            return AUTH_TOKEN_PATH.read_text().strip() or None
        except OSError:
            return None
    return None


def resolve_ca_bundle() -> Union[str, bool]:
    """Return the CA bundle path, or True for system trust."""
    env = os.environ.get("SAGE_CA_BUNDLE")
    if env:
        return env
    if CA_BUNDLE_PATH.is_file():
        return str(CA_BUNDLE_PATH)
    return True


def session() -> requests.Session:
    """Return a process-wide requests.Session preconfigured for Sage.

    Cached so repeated calls share connection pools.
    """
    global _session
    if _session is None:
        s = requests.Session()
        token = load_auth_token()
        if token:
            s.headers["Authorization"] = f"Bearer {token}"
        s.verify = resolve_ca_bundle()
        _session = s
    return _session


def reset_session() -> None:
    """Drop the cached session — useful in tests and after token/CA changes."""
    global _session
    if _session is not None:
        try:
            _session.close()
        except Exception:
            pass
        _session = None


def httpx_kwargs() -> dict:
    """Return kwargs for httpx.{Async,}Client that mirror the auth/verify config."""
    kwargs: dict = {"verify": resolve_ca_bundle()}
    token = load_auth_token()
    if token:
        kwargs["headers"] = {"Authorization": f"Bearer {token}"}
    return kwargs


def install_default_auth(module) -> None:
    """Monkey-patch a `requests` module so its top-level get/post/etc.

    automatically inject Authorization and verify=ca_bundle defaults.

    Idempotent — sets `module._sage_patched = True` after the first call.
    Caller-supplied kwargs always win over the defaults.

    This keeps every existing `requests.get(...)` call site working without
    edits while still picking up bearer-token auth and the cluster CA.
    """
    if getattr(module, "_sage_patched", False):
        return

    methods = ("get", "post", "put", "delete", "head", "options", "patch", "request")
    originals = {m: getattr(module, m) for m in methods}

    def _make(name, original):
        def wrapper(*args, **kwargs):
            token = load_auth_token()
            if token:
                headers = dict(kwargs.get("headers") or {})
                headers.setdefault("Authorization", f"Bearer {token}")
                kwargs["headers"] = headers
            kwargs.setdefault("verify", resolve_ca_bundle())
            return original(*args, **kwargs)

        wrapper.__name__ = name
        wrapper.__qualname__ = f"_sage_authed_{name}"
        return wrapper

    for m, original in originals.items():
        setattr(module, m, _make(m, original))
    module._sage_patched = True


__all__ = [
    "session",
    "reset_session",
    "load_auth_token",
    "resolve_ca_bundle",
    "httpx_kwargs",
    "httpx",
    "requests",
]
