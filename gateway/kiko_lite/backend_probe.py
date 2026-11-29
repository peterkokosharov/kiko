# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""One test request to a backend: ``GET <base_url>/models`` with its key (stdlib urllib, no redirects).

Used by the management API (``POST /kiko/v1/backends/{name}/test``) and the supervisor's health check. The reply is
``{"ok", "ms", "status", "error", "upstream_models"}``; ``status`` is ``ok`` / ``auth_failed`` (401 / 403) /
``down``. The key goes only into the Authorization header of this one request to the backend's own base; the error
text is redacted by the caller and never holds the key.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from .backends import is_loopback_url

MAX_MODELS = 500


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None  # the key must never follow a redirect elsewhere


def _opener(base: str) -> urllib.request.OpenerDirector:
    handlers: list[Any] = [_NoRedirect()]
    if is_loopback_url(base):
        handlers.append(urllib.request.ProxyHandler({}))  # loopback never through a proxy
    return urllib.request.build_opener(*handlers)


def probe(base_url: str, key: str | None, timeout: float = 15.0) -> dict[str, Any]:
    url = str(base_url or "").rstrip("/") + "/models"
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "kiko-backend-test"})
    if key:
        req.add_header("Authorization", "Bearer " + key)
    t0 = time.perf_counter()
    try:
        with _opener(url).open(req, timeout=timeout) as r:
            raw = r.read(4 * 1024 * 1024)
        ms = int((time.perf_counter() - t0) * 1000)
    except urllib.error.HTTPError as e:
        ms = int((time.perf_counter() - t0) * 1000)
        status = "auth_failed" if e.code in (401, 403) else "down"
        return {"ok": False, "ms": ms, "status": status, "error": f"HTTP {e.code}", "upstream_models": []}
    except (OSError, ValueError) as e:
        ms = int((time.perf_counter() - t0) * 1000)
        return {"ok": False, "ms": ms, "status": "down", "error": type(e).__name__ + ": " +
                str(getattr(e, "reason", e))[:150], "upstream_models": []}
    ids: list[str] = []
    try:
        data = json.loads(raw.decode("utf-8"))
        items = data.get("data") if isinstance(data, dict) else None
        for item in items if isinstance(items, list) else []:
            mid = item.get("id") if isinstance(item, dict) else None
            if isinstance(mid, str) and mid and len(ids) < MAX_MODELS:
                ids.append(mid)
    except ValueError:  # includes UnicodeDecodeError
        pass  # it answered: alive, but no model list
    return {"ok": True, "ms": ms, "status": "ok", "error": None, "upstream_models": ids}
