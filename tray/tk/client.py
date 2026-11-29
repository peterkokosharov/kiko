# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Sonnet, claude-opus-5-5
# AI models: claude-sonnet-5-5
"""HTTP+JSON client for kiko-lite (blocking; call it from a worker thread, never from the Tk loop)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

_JSON_TYPE = "application/json"

TIMEOUT = 5.0


class Unreachable(Exception):
    """kiko-lite did not answer (refused, timeout, DNS, bad JSON)."""


class ApiError(Unreachable):
    """The server answered an error status: ``status``, error ``code`` and ``body`` (parsed JSON or None; an
    import refusal carries the whole report there). The text is the server's message."""

    def __init__(self, message: str, status: int = 0, code: str = "", body: Any = None) -> None:
        super().__init__(message)
        self.status, self.code, self.body = status, code, body


class AuthNeeded(Exception):
    """HTTP 401/403: a client key (--key / KIKO_TK_KEY) is needed or wrong."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: the x-api-key header must not be sent anywhere else."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None  # urllib then raises the 3xx as HTTPError


_OPENER = urllib.request.build_opener(_NoRedirect)


def get_json(base: str, path: str, key: str = "", timeout: float = TIMEOUT) -> Any:
    req = urllib.request.Request(base.rstrip("/") + path, headers={"Accept": _JSON_TYPE})
    if key:
        req.add_header("x-api-key", key)
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            raise Unreachable(f"redirect refused (HTTP {e.code})") from e
        if e.code in (401, 403):
            raise AuthNeeded(f"HTTP {e.code}") from e
        raise Unreachable(f"HTTP {e.code}") from e
    except (OSError, ValueError) as e:  # URLError, timeout, ConnectionError, JSONDecodeError
        raise Unreachable(str(getattr(e, "reason", e))) from e


def health(base: str, timeout: float = TIMEOUT) -> bool:
    try:
        return get_json(base, "/health", "", timeout).get("status") == "ok"
    except (Unreachable, AuthNeeded, AttributeError):
        return False


def fetch_status(base: str, key: str = "", timeout: float = TIMEOUT) -> dict[str, Any]:
    """GET /ui/api/status: {"server": {...}, "models": [...], "requests": [...]}."""
    data = get_json(base, "/ui/api/status", key, timeout)
    if not isinstance(data, dict) or "models" not in data:
        raise Unreachable("unexpected answer from /ui/api/status")
    return data


def post_json(base: str, path: str, body: Any, key: str = "", timeout: float = 60.0) -> Any:
    """POST a JSON body (the management API); the server's error message is raised as ``Unreachable`` text.

    The timeout is long because enabling a model pings it first."""
    req = urllib.request.Request(base.rstrip("/") + path, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Accept": _JSON_TYPE, "Content-Type": _JSON_TYPE})
    if key:
        req.add_header("x-api-key", key)
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise AuthNeeded(f"HTTP {e.code}") from e
        raise _api_error(e) from e
    except (OSError, ValueError) as e:
        raise Unreachable(str(getattr(e, "reason", e))) from e


def _api_error(e: urllib.error.HTTPError) -> ApiError:
    body: Any = None
    try:
        body = json.loads(e.read().decode("utf-8"))
    except (OSError, ValueError):
        pass
    err = body.get("error") if isinstance(body, dict) else None
    err = err if isinstance(err, dict) else {}
    msg = str(err.get("message") or "")
    return ApiError(msg or f"HTTP {e.code}", e.code, str(err.get("code") or ""), body)


def request_raw(base: str, method: str, path: str, key: str = "", data: bytes | None = None,
                content_type: str = "text/plain; charset=utf-8", timeout: float = 60.0) -> bytes:
    """Any method with a raw body, the raw reply (file export / import); errors as in ``post_json``."""
    req = urllib.request.Request(base.rstrip("/") + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", content_type)
    if key:
        req.add_header("x-api-key", key)
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise AuthNeeded(f"HTTP {e.code}") from e
        if 300 <= e.code < 400:
            raise Unreachable(f"redirect refused (HTTP {e.code})") from e
        raise _api_error(e) from e
    except (OSError, ValueError) as e:
        raise Unreachable(str(getattr(e, "reason", e))) from e
