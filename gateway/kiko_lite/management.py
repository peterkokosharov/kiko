# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Opus, claude-opus-5-5
# AI models: claude-opus-5-5
"""Loopback management API of kiko-lite: ``/kiko/v1/*`` for the native tray (docs/API-CONTRACT.md).

The tray's icon and colours come from ``GET /health``; every dialog comes from here. The data is the
same the read-only web page shows (DB rows, key NAMES, recent billing), shaped to the tray contract.
No endpoint returns a key value, and log lines are redacted before they leave the process.
"""
from __future__ import annotations

import hmac
import logging
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any, Callable

import kikolib
from kikolib import config as kconfig
from kikolib import server
from kikolib.server import JsonResponse, Request, StreamResponse

from . import catalog_xml, doctor, exchange, model_api
from . import keys as key_names
from .db import now_iso

_MSG_BAD_MODEL_NAME = "invalid model name"
_MSG_BODY_NOT_OBJECT = "body must be a JSON object"

logger = logging.getLogger("kiko_lite.management")
TOKEN_FILE = "api-token"  # ~/.kiko/api-token, mode 0600, first line
TOKEN_ENV = "KIKO_API_TOKEN"
API_VERSION = 1
_NAME = re.compile(r"[A-Za-z0-9._:-]+\Z")
_CLASS = re.compile(r"[A-Z0-9_]+\Z")
_KEY_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}\Z")  # NOSONAR ASCII on purpose: Python's \w and \d also match non-ASCII letters and digits
# Enabling a model waits for its test answer at most this long; below the tk tray's 60 s POST timeout, so the tray
# never gives up (and shows a failure) while the server may still enable the model.
ENABLE_PING_TIMEOUT = 40.0
# Common secret shapes, cut down before anything is sent to the tray (which redacts again).
_SECRET = re.compile(r"\b(?:sk-|rk-|gh[pousr]_|AIza|xox[baprs]-|nvidia_api_)[A-Za-z0-9_\-]{8,}")


def _redact(line: str) -> str:
    text = _SECRET.sub("***REDACTED***", line)
    # "key=...", "Bearer ...", "x-api-key: ..." -- mask the value, never echo it.
    text = re.sub(r"(?i)\b(key|token|api[_-]?key|authorization)(\s*[:=]\s*)(bearer\s+)?\S+",
                  lambda m: m.group(1) + m.group(2) + (m.group(3) or "") + "***REDACTED***", text)
    return text


def token_for(db_path: Path) -> str:
    """Management token: env wins; else read ~/.kiko/api-token, creating it 0600 on first start.

    The value is returned to the caller (to build and check requests) and never logged or exposed by a route.
    """
    env = os.environ.get(TOKEN_ENV, "").strip()
    if env:
        return env
    path = Path(db_path).parent / TOKEN_FILE
    try:
        value = path.read_text(encoding="utf-8").splitlines()[0].strip()
        if value:
            return value
    except (OSError, IndexError):
        pass
    value = secrets.token_hex(32)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(value + "\n")
    except FileExistsError:
        value = path.read_text(encoding="utf-8").splitlines()[0].strip() or value
    except OSError:
        pass  # read-only home: still run, the token only lives in this process
    return value


def _err(status: int, code: str, message: str) -> JsonResponse:
    """The contract's error body (the rest of the gateway uses ``type``; the tray only reads ``message``)."""
    return JsonResponse({"error": {"code": code, "message": message}}, status=status,
                        headers={"Cache-Control": "no-store"})


def _loopback(req: Request) -> JsonResponse | None:
    host = req.headers.get("host")
    peer = req.client[0] if req.client else ""
    if host is None or not server._is_loopback(server._host_only(host)) or not server._is_loopback(peer):
        return _err(403, "forbidden", "the management API is for loopback only")
    return None


def _int_param(req: Request, name: str, default: int, lo: int, hi: int) -> tuple[int, JsonResponse | None]:
    raw = req.query.get(name)
    if raw is None or raw == "":
        return default, None
    if not re.fullmatch(r"\d+", raw):
        return 0, _err(400, "bad_request", f"{name} must be a whole number")
    value = int(raw)
    if not lo <= value <= hi:
        return 0, _err(400, "bad_request", f"{name} must be between {lo} and {hi}")
    return value, None


def _guarded(fn: Callable[["ManagementAPI", Request], JsonResponse]
             ) -> Callable[["ManagementAPI", Request], JsonResponse]:
    """Loopback + management token before any route body runs."""
    def wrapped(self: "ManagementAPI", req: Request) -> JsonResponse:
        denied = _loopback(req)
        if denied is not None:
            return denied
        supplied = req.headers.get("authorization", "")
        if supplied[:7].lower() == "bearer ":
            supplied = supplied[7:].strip()
        else:
            supplied = req.headers.get("x-api-key", "").strip()
        expected = self.token.encode("utf-8")
        if not supplied or not hmac.compare_digest(supplied.encode("utf-8"), expected):
            return _err(401, "unauthorized", "invalid management token")
        return fn(self, req)
    return wrapped


def _tail(path: Path, lines: int) -> list[str]:
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 262144))
            return [ln.decode("utf-8", "replace") for ln in fh.read().splitlines()[-lines:]]
    except OSError:
        return []


class ManagementAPI:
    def __init__(self, db: Any, db_path: Path, port: int, token: str,
                 env_file: Any | None = None, page: Any | None = None) -> None:
        self.db, self.db_path, self.port = db, Path(db_path), port
        self.token, self.env_file, self.page = token, env_file, page
        self.started = time.time()
        # Enabling pings first; ``install`` wires the gateway's direct probe, tests may replace it.
        self.pinger: Callable[..., tuple[bool, str]] = lambda _alias, timeout=None: (False, "no gateway in this process")
        # ``install``: the gateway's monthly-cap gate (a message while it refuses traffic, else None)
        self.capped: Callable[[], str | None] = lambda: None
        self.on_change: Callable[[], None] = lambda: None  # ``install``: drop the gateway's cached catalog
        # None: kiko.toml / [logs] file of the process config dir; a mapping {"KIKO_CONFIG_DIR": dir}: that dir only
        self.config_env: Any | None = None
        self.home: Any | None = None  # kiko home (config_dir rule); None = the config dir
        self.supervisor: Any | None = None  # kiko_runtime_lib.supervisor.BackendSupervisor (start / stop / pid)

    def _toml(self) -> dict[str, Any] | None:
        return None if self.config_env is None else kconfig.load_config(self.config_env)

    @_guarded
    def status(self, req: Request) -> JsonResponse:
        rows = self.db.models()
        return JsonResponse({
            "api_version": API_VERSION, "version": getattr(kikolib, "__version__", ""), "state": "ok",
            "uptime_s": int(time.time() - self.started), "pid": os.getpid(), "db_path": str(self.db_path),
            "models_enabled": sum(1 for r in rows if r.get("enabled")),
        })

    def _model_out(self, r: dict[str, Any], seen: dict[str, Any] | None = None,
                   backends: dict[str, Any] | None = None) -> dict[str, Any]:
        """One row of ``GET /kiko/v1/models``: the v11 fields plus (v13) alias, backend, upstream_model, full_id,
        profile, confidential_ok, backend_status, own_key_ref (None = the backend's key). Old trays ignore them."""
        seen = {} if seen is None else seen
        if backends is None:
            backends = {b["name"]: b for b in self.db.list_backends()}
        b = backends.get(r.get("backend") or "")
        roles = r.get("roles") or [r.get("model_class") or "SONNET"]
        ref = key_names.effective_key_ref(r, b.get("key_ref") if b else None)
        if ref is not None and ref not in seen:
            seen[ref] = key_names.key_status(ref, self.env_file)
        st = seen.get(ref) if ref is not None else None
        own = r.get("confidential_ok")
        if own is not None:
            conf = bool(own)
        else:
            conf = bool(b.get("confidential_ok", 1)) if b else True
        return {"name": r["alias"], "class": r.get("model_class") or "SONNET",
                "roles": roles, "roles_text": ", ".join(roles),
                "enabled": bool(r.get("enabled")), "status": r.get("status") or "unknown",
                "context_window": r.get("context_window"), "max_output": r.get("max_output"),
                "key_ref": ref, "key_present": bool(st and st["present"]),
                "key_hint": st["hint"] if st else None, "key_legacy": bool(st and st.get("legacy")),
                "last_ping_at": r.get("last_ping_at"),
                "last_ping_ok": None if r.get("last_ping_ok") is None else bool(r["last_ping_ok"]),
                "last_ping_ms": r.get("last_ping_ms"), "last_ping_error": r.get("last_ping_error"),
                "alias": r["alias"], "backend": r.get("backend") if b else None, "own_key_ref": r.get("key_ref"),
                "upstream_model": r.get("upstream_model"),
                "full_id": f"{b['name']}/{r['upstream_model']}" if b and r.get("upstream_model") else None,
                "profile": b.get("profile") if b else None, "confidential_ok": conf,
                "backend_status": b.get("status") if b else None}

    @_guarded
    def models(self, req: Request) -> JsonResponse:
        seen: dict[str, dict[str, Any]] = {}  # one keystore lookup per distinct key reference
        backends = {b["name"]: b for b in self.db.list_backends()}
        return JsonResponse({"models": [self._model_out(r, seen, backends) for r in self.db.models()]})

    def ping_and_store(self, alias: str, timeout: float | None = None) -> dict[str, Any] | None:
        """One ping through ``pinger`` (the gateway's probe, as ``enabled`` uses it), stored with ``record_ping``;
        returns ``{"name","ok","ms","error","at"}``; a success also sets ``models.status`` ok. None (nothing sent,
        nothing stored) for an unknown model or a paid one while the monthly cap refuses traffic. The error text is
        redacted and at most 200 characters. A failed ping never writes status "error": as for the health prober,
        an unclear answer (rate limit, odd reply; the pinger calls it a failure) must not evict a model."""
        row = self.db.get_model(alias)
        if row is None or (doctor._paid(row) and self.capped()):
            return None
        t0 = time.perf_counter()
        try:
            ok, note = self.pinger(alias) if timeout is None else self.pinger(alias, timeout)
        except Exception as e:  # a ping must never break the route
            ok, note = False, type(e).__name__
        ms = int((time.perf_counter() - t0) * 1000)
        error = None if ok else _redact(str(note or "no answer"))[:200]
        self.db.record_ping(alias, bool(ok), ms, error, ts=(at := now_iso()))
        if ok and row.get("status") != "ok" and self.db.set_status(alias, "ok", ts=at):
            self.on_change()  # routing sees the new status now, not after the catalog TTL
        return {"name": alias, "ok": bool(ok), "ms": ms, "error": error, "at": at}

    @_guarded
    def ping(self, req: Request) -> JsonResponse:
        """``POST /kiko/v1/models/{name}/ping``: one minimal request to the model's own upstream (as ``enabled``
        does: no routing, also for a disabled model, at most 40 s), stored and returned. 409 cap_reached for a paid
        model while the monthly cap is reached (nothing sent, nothing stored)."""
        name = req.params.get("name", "")
        if not _NAME.fullmatch(name):
            return _err(400, "bad_request", _MSG_BAD_MODEL_NAME)
        row = self.db.get_model(name)
        if not row:
            return _err(404, "not_found", f"unknown model {name}")
        cap = self.capped() if doctor._paid(row) else None
        res = None if cap else self.ping_and_store(name)
        if res is None:
            return _err(409, "cap_reached", f"{name} is a paid model and the monthly cap is reached; not pinged")
        return JsonResponse(res, headers={"Cache-Control": "no-store"})

    @_guarded
    def set_key_ref(self, req: Request) -> JsonResponse:
        """``POST /kiko/v1/models/{name}/key_ref`` ``{"key_ref": "keystore:NAME"}``: where the key lives. The key
        value itself never travels over this API."""
        name = req.params.get("name", "")
        if not _NAME.fullmatch(name):
            return _err(400, "bad_request", _MSG_BAD_MODEL_NAME)
        body = req.json()
        try:
            source, profile, key = key_names.parse_key_ref(body.get("key_ref") if isinstance(body, dict) else None)
            ref = key_names.format_key_ref(source, key, profile)
            found = self.db.set_key_ref(name, ref)
        except ValueError as e:
            return _err(400, getattr(e, "code", "bad_request"), str(e))
        if not found:
            return _err(404, "not_found", f"unknown model {name}")
        self.on_change()  # the gateway uses the new key NAME at once
        st = key_names.key_status(ref, self.env_file)
        return JsonResponse({"name": name, "key_ref": ref, "key_present": bool(st["present"])})

    def _upstream_timeout(self) -> float:
        try:
            v = float(kconfig.value("proxy.upstream_timeout") if self.config_env is None
                      else kconfig.value("proxy.upstream_timeout", self._toml()))
        except (TypeError, ValueError):
            return exchange.DEFAULT_TIMEOUT
        return v if v > 0 else exchange.DEFAULT_TIMEOUT

    @_guarded
    def export(self, req: Request) -> Any:
        """``GET /kiko/v1/export?format=xml|yaml|litellm``: the model list as a file; key NAMES only."""
        fmt = req.query.get("format", "xml")
        if fmt not in exchange.FORMATS:
            return _err(400, "bad_request", f"format must be one of {', '.join(exchange.FORMATS)}")
        from .resolver import custom_provider_names  # late: resolver is heavy and only needed here
        data = exchange.export(self.db.models(), fmt, classes=self.db.classes(),
                               custom=custom_provider_names(self.db), upstream_timeout=self._upstream_timeout())
        filename = {"xml": "kiko-models.xml", "yaml": "kiko-models.yaml", "litellm": "config.yaml"}[fmt]
        return StreamResponse([data], headers={"Cache-Control": "no-store",
                                               "Content-Disposition": 'attachment; filename="' + filename + '"'},
                              content_type=exchange.CONTENT_TYPES[fmt])

    @_guarded
    def import_(self, req: Request) -> JsonResponse:
        """``POST /kiko/v1/import?format=..&dry_run=1|0[&allow_retarget=1][&prune=1]``: body = the file. Dry run is
        the default; the reply is the diff and what was applied. 400 with the same body when it is refused."""
        fmt = req.query.get("format", "xml")
        if fmt not in exchange.FORMATS:
            return _err(400, "bad_request", f"format must be one of {', '.join(exchange.FORMATS)}")
        flags: dict[str, bool] = {}
        for flag, default in (("dry_run", "1"), ("allow_retarget", "0"), ("prune", "0")):
            raw = req.query.get(flag, default)
            if raw not in ("0", "1"):
                return _err(400, "bad_request", f"{flag} must be 0 or 1")
            flags[flag] = raw == "1"
        res = exchange.run_import(self.db_path, req.body or b"", fmt, **flags)
        if res["applied"]:
            self.on_change()
        return JsonResponse(res, status=400 if res["errors"] else 200, headers={"Cache-Control": "no-store"})

    @_guarded
    def doctor(self, req: Request) -> JsonResponse:
        """``GET /kiko/v1/doctor[?ping=1]``: the report of ``kiko_lite.doctor``; ``ping=1`` pings every mappable
        model whose key is present, 4 at a time (results stored; paid ones skipped while the cap is reached)."""
        raw = req.query.get("ping", "0")
        if raw not in ("0", "1"):
            return _err(400, "bad_request", "ping must be 0 or 1")
        rep = doctor.report(self.db, self.env_file, ping=self.ping_and_store, live=raw == "1", capped=self.capped)
        return JsonResponse(rep, headers={"Cache-Control": "no-store"})

    @_guarded
    def models_xml(self, req: Request) -> StreamResponse:
        """The whole catalog as XML (docs/schema/kiko-models.xsd); key NAMES only. Same loopback + token rules."""
        return StreamResponse([catalog_xml.export_xml(self.db.models())],
                              headers={"Cache-Control": "no-store"}, content_type="application/xml; charset=utf-8")

    @_guarded
    def classes(self, req: Request) -> JsonResponse:
        return JsonResponse({"classes": [{"name": c["name"], "keyword": c["keyword"],
                                          "role": c.get("role") or ""} for c in self.db.classes()]})

    @_guarded
    def set_class(self, req: Request) -> JsonResponse:
        name = req.params.get("name", "")
        if not _NAME.fullmatch(name):
            return _err(400, "bad_request", _MSG_BAD_MODEL_NAME)
        body = req.json()
        cls = body.get("class") if isinstance(body, dict) else None
        if not isinstance(cls, str) or not _CLASS.fullmatch(cls):
            return _err(400, "bad_request", "invalid class name")
        if cls not in {c["name"] for c in self.db.classes()}:
            return _err(400, "bad_request", f"unknown class {cls}")
        if not self.db.set_model_class(name, cls):
            return _err(404, "not_found", f"unknown model {name}")
        return JsonResponse({"name": name, "class": cls})

    @_guarded
    def set_roles(self, req: Request) -> JsonResponse:
        """``POST /kiko/v1/models/{name}/roles`` ``{"roles": ["OPUS", "CODER"], "primary": "OPUS"?}``: replace the
        roles of a model (at least one; the primary is kept when it is still listed, else the first)."""
        name = req.params.get("name", "")
        if not _NAME.fullmatch(name):
            return _err(400, "bad_request", _MSG_BAD_MODEL_NAME)
        body = req.json()
        roles = body.get("roles") if isinstance(body, dict) else None
        primary = body.get("primary") if isinstance(body, dict) else None
        if (not isinstance(roles, list) or not roles or len(roles) > 64
                or not all(isinstance(x, str) and _CLASS.fullmatch(x) for x in roles)):
            return _err(400, "bad_request", "roles must be a non-empty list of class names")
        if primary is not None and not (isinstance(primary, str) and _CLASS.fullmatch(primary)):
            return _err(400, "bad_request", "invalid primary class name")
        try:
            found = self.db.set_roles(name, roles, primary)
        except ValueError as e:
            return _err(400, "bad_request", str(e))
        if not found:
            return _err(404, "not_found", f"unknown model {name}")
        row = self.db.get_model(name) or {}
        return JsonResponse({"name": name, "class": row.get("model_class"), "roles": row.get("roles", [])})

    @_guarded
    def set_enabled(self, req: Request) -> JsonResponse:
        """``POST /kiko/v1/models/{name}/enabled`` ``{"enabled": true|false}``. Disabling is immediate; enabling first
        asks the model for one answer through kiko and is refused (409, with the reason) when it does not answer."""
        name = req.params.get("name", "")
        if not _NAME.fullmatch(name):
            return _err(400, "bad_request", _MSG_BAD_MODEL_NAME)
        body = req.json()
        want = body.get("enabled") if isinstance(body, dict) else None
        if not isinstance(want, bool):
            return _err(400, "bad_request", "enabled must be true or false")
        row = self.db.get_model(name)
        if not row:
            return _err(404, "not_found", f"unknown model {name}")
        if want and not row.get("enabled"):
            res = self.ping_and_store(name)  # stored like a ping from the Ping button
            ok, note = (res["ok"], res["error"]) if res is not None else (False, "monthly cap reached")
            if not ok:
                return _err(409, "ping_failed", f"{name} did not answer a test request ({note}); left disabled")
        self.db.set_enabled(name, want)
        self.on_change()  # routing sees the change now, not after the catalog TTL
        return JsonResponse({"name": name, "enabled": want})

    @_guarded
    def keys(self, req: Request) -> JsonResponse:
        names: list[str] = []
        for entry in self.db.models():
            n = entry.get("api_key_env")
            if isinstance(n, str) and _KEY_NAME.fullmatch(n):
                names.append(n)
        try:
            from . import providers as ptable
            for entry in ptable.PROVIDERS.values():
                names.extend(n for n in (entry.get("key_names") or ())
                             if isinstance(n, str) and _KEY_NAME.fullmatch(n))
        except Exception:
            pass
        out = []
        for name in dict.fromkeys(names):
            try:
                present = bool(key_names.key_source(name, self.env_file))
            except Exception:
                present = False
            out.append({"name": name, "present": present})
        return JsonResponse({"keys": out})

    def _cap(self) -> float | None:
        raw = self.db.settings().get("monthly_cap_usd")
        if raw in (None, ""):
            raw = (kconfig.value("billing.monthly_cap_usd") if self.config_env is None
                   else kconfig.value("billing.monthly_cap_usd", self._toml()))
        try:
            cap = float(raw)
        except (TypeError, ValueError):
            return None
        return cap if cap > 0 else None

    @_guarded
    def costs(self, req: Request) -> JsonResponse:
        days, bad = _int_param(req, "days", 30, 1, 365)
        if bad is not None:
            return bad
        per_model = []
        for row in self.db.billing_summary(days):
            per_model.append({"model": row.get("model") or "?", "usd": float(row.get("cost_usd") or 0),
                              "tokens_in": int(row.get("tokens_in") or 0),
                              "tokens_out": int(row.get("tokens_out") or 0)})
        today = 0.0
        try:
            rows = self.db.query("SELECT COALESCE(SUM(cost_usd),0) AS usd FROM billing"
                                 " WHERE date(ts)=date('now') AND (route IS NULL OR route IS NOT 'probe')")
            today = float(rows[0]["usd"]) if rows else 0.0
        except Exception:
            pass
        return JsonResponse({"days": days, "today_usd": today,
                             "period_usd": sum(m["usd"] for m in per_model),
                             "cap_usd": self._cap(), "per_model": per_model})

    @_guarded
    def logs(self, req: Request) -> JsonResponse:
        lines, bad = _int_param(req, "lines", 200, 1, 1000)
        if bad is not None:
            return bad
        log_file = kconfig.log_file() if self.config_env is None else kconfig.log_file(self._toml(), self.config_env)
        out = _tail(log_file, lines) if log_file else []
        if not out:  # no [logs] file: show what the DB has, newest last
            try:
                rows = self.db.query("SELECT ts, model, route, error FROM billing ORDER BY id DESC LIMIT ?",
                                     (lines,))
                out = [f"{r['ts']} {r['model']} {r.get('route') or ''} "
                       f"{'ERROR ' + str(r['error']) if r.get('error') else 'ok'}" for r in rows]
                out.reverse()
            except Exception:
                out = []
        return JsonResponse({"lines": [_redact(line) for line in out]})

    # ---- v13: backends, v13 models, accounts (docs/design/2026-11-28-backends-and-routing.md sec. 6) -----------

    def _home(self) -> Path:
        if self.home is not None:
            return Path(self.home)
        if self.config_env is not None and self.config_env.get(kconfig.CONFIG_DIR_ENV):
            return Path(self.config_env[kconfig.CONFIG_DIR_ENV])
        return kconfig.config_dir()

    def _backend_out(self, b: dict[str, Any], seen: dict[str, Any]) -> dict[str, Any]:
        ref = b.get("key_ref")
        if ref and ref not in seen:
            seen[ref] = key_names.key_status(ref, self.env_file)
        st = seen.get(ref) if ref else None
        info = self.supervisor.info(b["name"]) if self.supervisor is not None else {"pid": None}
        return {k: b.get(k) for k in ("name", "kind", "provider_type", "base_url", "quirks", "launcher", "port",
                                      "config_dir", "auth", "key_ref", "vendor", "profile", "status", "status_at",
                                      "status_error", "status_ms", "note", "sort")} | {
            "managed": bool(b.get("managed")), "autostart": bool(b.get("autostart")),
            "allow_env_keys": bool(b.get("allow_env_keys")), "confidential_ok": bool(b.get("confidential_ok")),
            "enabled": bool(b.get("enabled")), "key_present": bool(st and st["present"]),
            "key_legacy": bool(st and st.get("legacy")), "pid": info.get("pid"), "models": int(b.get("models") or 0)}

    @staticmethod
    def _rule(e: Exception) -> JsonResponse:
        code = getattr(e, "code", "bad_request")
        status = {"exists": 409, "in_use": 409, "not_found": 404}.get(code, 400)
        return _err(status, code, _redact(str(e)))

    @_guarded
    def backends(self, req: Request) -> JsonResponse:
        seen: dict[str, Any] = {}
        return JsonResponse({"backends": [self._backend_out(b, seen) for b in self.db.list_backends()]},
                            headers={"Cache-Control": "no-store"})

    def _body(self, req: Request) -> dict[str, Any] | None:
        try:
            body = req.json()
        except Exception:
            return None
        return body if isinstance(body, dict) else None

    @_guarded
    def create_backend(self, req: Request) -> JsonResponse:
        """``POST /kiko/v1/backends`` ``{"name", ...fields}``; ``{"name": "claude-personal", "from_catalogue":
        true}`` takes the catalogue defaults (fields in the body override them)."""
        from . import backends as B
        body = self._body(req)
        if body is None or not isinstance(body.get("name"), str):
            return _err(400, "bad_request", "body must be a JSON object with a name")
        name = body.pop("name")
        try:
            fields = B.catalogue_fields(name) if body.pop("from_catalogue", False) else {}
            fields.update(body)
            row = self.db.create_backend(name, fields, home=self._home())
        except ValueError as e:
            return self._rule(e)
        self.on_change()
        return JsonResponse(self._backend_out(row, {}), status=201)

    @_guarded
    def update_backend(self, req: Request) -> JsonResponse:
        name = req.params.get("name", "")
        body = self._body(req)
        if body is None:
            return _err(400, "bad_request", _MSG_BODY_NOT_OBJECT)
        try:
            row = self.db.update_backend(name, body, home=self._home())
        except ValueError as e:
            return self._rule(e)
        if row is None:
            return _err(404, "not_found", f"unknown backend {name}")
        self.on_change()
        return JsonResponse(self._backend_out(row, {}))

    @_guarded
    def delete_backend(self, req: Request) -> JsonResponse:
        name = req.params.get("name", "")
        body = self._body(req) or {}
        if self.db.get_backend(name) is None:
            return _err(404, "not_found", f"unknown backend {name}")
        if self.supervisor is not None and self.supervisor.info(name).get("running"):
            return _err(409, "backend_running", f"stop backend {name} first")
        try:
            self.db.delete_backend(name, disable_models=body.get("models") == "disable")
        except ValueError as e:
            return self._rule(e)
        self.on_change()
        return JsonResponse({"name": name, "deleted": True})

    def _backend_key(self, b: dict[str, Any]) -> str | None:
        """The backend's key value for one test request (never returned): a managed backend's token, else the
        gateway's lookup of its reference (a path ref by its full path)."""
        if self.supervisor is not None and b.get("managed"):
            try:
                return self.supervisor.token(b["name"]) if self.supervisor.token_file(b["name"]).is_file() else None
            except OSError:
                return None
        ref = b.get("key_ref")
        if not ref or b.get("auth") == "none":
            return None
        try:
            src, prof, name = key_names.parse_key_ref(ref)
        except ValueError:
            return None
        if prof:
            return key_names.profile_get(prof, name) or key_names.legacy_get(name)
        value, _ = key_names._lookup_value(src, name, self.env_file)
        return value

    @_guarded
    def test_backend(self, req: Request) -> JsonResponse:
        """``POST /kiko/v1/backends/{name}/test``: one ``GET <base>/models`` with the backend's key; stored as the
        backend's status. ``{"ok","ms","error","upstream_models"}``."""
        from .backend_probe import probe
        name = req.params.get("name", "")
        b = self.db.get_backend(name)
        if b is None:
            return _err(404, "not_found", f"unknown backend {name}")
        res = probe(str(b.get("base_url") or ""), self._backend_key(b), timeout=15.0)
        error = _redact(res["error"])[:200] if res["error"] else None
        self.db.set_backend_status(name, res["status"], error, res["ms"])
        self.on_change()
        return JsonResponse({"name": name, "ok": res["ok"], "ms": res["ms"], "status": res["status"], "error": error,
                             "upstream_models": res["upstream_models"]}, headers={"Cache-Control": "no-store"})

    def _supervised(self, req: Request, action: str) -> JsonResponse:
        name = req.params.get("name", "")
        b = self.db.get_backend(name)
        if b is None:
            return _err(404, "not_found", f"unknown backend {name}")
        if not b.get("managed"):
            return _err(409, "not_managed", f"backend {name} is not managed by kiko")
        if self.supervisor is None:
            return _err(409, "no_supervisor", "this kiko runs no backend supervisor")
        try:
            info = getattr(self.supervisor, action)(name)
        except Exception as e:  # SupervisorError carries code and status
            return _err(getattr(e, "status", 409), getattr(e, "code", "failed"), _redact(str(e))[:300])
        return JsonResponse(info)

    @_guarded
    def start_backend(self, req: Request) -> JsonResponse:
        return self._supervised(req, "start")

    @_guarded
    def stop_backend(self, req: Request) -> JsonResponse:
        return self._supervised(req, "stop")

    @_guarded
    def create_model(self, req: Request) -> JsonResponse:
        """``POST /kiko/v1/models`` ``{alias, backend, upstream_model, roles, key_ref?, confidential_ok?,
        context_window?, max_output?}``: added disabled (enabling pings first)."""
        body = self._body(req)
        if body is None:
            return _err(400, "bad_request", _MSG_BODY_NOT_OBJECT)
        allowed = {"alias", "backend", "upstream_model", "roles", "key_ref", "confidential_ok", "context_window",
                   "max_output", "priority"}
        bad = sorted(set(body) - allowed)
        if bad:
            return _err(400, "bad_request", f"unknown field {', '.join(bad)}")
        try:
            self.db.create_model(body.get("alias"), body.get("backend"), body.get("upstream_model"),
                                 roles=body.get("roles"), key_ref=body.get("key_ref"),
                                 confidential_ok=body.get("confidential_ok"),
                                 context_window=body.get("context_window"), max_output=body.get("max_output"),
                                 priority=body.get("priority", 100))
        except ValueError as e:
            return self._rule(e)
        self.on_change()
        return JsonResponse(self._model_out(self.db.get_model(body["alias"]) or {}), status=201)

    @_guarded
    def update_model(self, req: Request) -> JsonResponse:
        name = req.params.get("name", "")
        if not _NAME.fullmatch(name):
            return _err(400, "bad_request", _MSG_BAD_MODEL_NAME)
        body = self._body(req)
        if body is None:
            return _err(400, "bad_request", _MSG_BODY_NOT_OBJECT)
        try:
            new = self.db.update_model(name, body)
        except ValueError as e:
            return self._rule(e)
        if new is None:
            return _err(404, "not_found", f"unknown model {name}")
        self.on_change()
        return JsonResponse(self._model_out(self.db.get_model(new) or {}))

    @_guarded
    def delete_model(self, req: Request) -> JsonResponse:  # 409 last_of_role unless {"force": true}
        return model_api.delete_model(self, req)

    @_guarded
    def key_status(self, req: Request) -> JsonResponse:  # GET /kiko/v1/key_status?ref=...: present, never the value
        return model_api.key_status(self, req)

    @_guarded
    def accounts(self, req: Request) -> JsonResponse:
        """``GET /kiko/v1/accounts``: per vendor the active account and its backends (name, profile, status)."""
        from . import backends as B
        settings = self.db.settings()
        out = []
        for vendor in B.VENDORS:
            rows = [b for b in self.db.list_backends() if b.get("vendor") == vendor]
            out.append({"vendor": vendor, "active": settings.get(B.ACTIVE_KEY.format(vendor=vendor)) or None,
                        "aliases": list(B.ACCOUNT_ALIASES[vendor]),
                        "backends": [{"name": b["name"], "profile": b.get("profile"), "status": b.get("status"),
                                      "enabled": bool(b.get("enabled"))} for b in rows]})
        return JsonResponse({"accounts": out}, headers={"Cache-Control": "no-store"})

    @_guarded
    def set_account(self, req: Request) -> JsonResponse:
        """``POST /kiko/v1/accounts/{vendor}/active`` ``{"backend": "claude-personal", "source": "tray"?}``: the
        manual switch (400 wrong vendor, 409 disabled); one log line per switch. Nothing switches by itself."""
        from . import backends as B
        vendor = req.params.get("vendor", "")
        if vendor not in B.VENDORS:
            return _err(400, "bad_vendor", f"unknown vendor {vendor[:40]}")
        body = self._body(req) or {}
        name = body.get("backend")
        source = body.get("source") if body.get("source") in ("tray", "api", "cli", "web") else "api"
        b = self.db.get_backend(name) if isinstance(name, str) else None
        if b is None:
            return _err(400, "unknown_backend", "backend must name an existing backend")
        if b.get("vendor") != vendor:
            return _err(400, "bad_vendor", f"backend {name} is not a {vendor} account")
        if not b.get("enabled"):
            return _err(409, "backend_disabled", f"backend {name} is disabled")
        key = B.ACTIVE_KEY.format(vendor=vendor)
        old = self.db.settings().get(key) or "-"
        self.db.set_setting(key, name)
        logger.info("account switch %s: %s -> %s (%s)", vendor, old, name, source)
        self.on_change()
        return JsonResponse({"vendor": vendor, "active": name, "previous": None if old == "-" else old})


def gateway_pinger(app: Any) -> tuple[Callable[[str], tuple[bool, str]], Callable[[], None]]:
    """(pinger, invalidate) for ``set_enabled``. The pinger sends one minimal request to the model's OWN upstream
    through the gateway's ``probe`` (no routing): ``/v1/messages`` does not serve a disabled model, and a name that
    contains a class keyword would be routed to another model of that class. No HTTP request to this same server."""
    gateway = getattr(app, "gateway", None)
    catalog = getattr(getattr(app, "health", None), "catalog", None)
    if gateway is None or catalog is None or not callable(getattr(gateway, "probe", None)):
        return (lambda _alias: (False, "no gateway in this process")), (lambda: None)

    def ping(alias: str, timeout: float | None = ENABLE_PING_TIMEOUT) -> tuple[bool, str]:
        catalog.invalidate()  # the row as it is now (key / target may have been edited a moment ago)
        info = catalog.snapshot().by_alias.get(alias)
        if info is None or info.mapped is None:
            return False, f"cannot be mapped: {info.error if info is not None else 'unknown model'}"
        verdict = gateway.probe(info.pname, info.mapped.model_id, timeout=timeout)
        if verdict is True:
            return True, "answered"
        return False, ("no answer" if verdict is False else "no clear answer (rate limited or an odd reply)")

    return ping, catalog.invalidate


def install(app: Any, db: Any, db_path: Path, port: int,
            env_file: Any | None = None, page: Any | None = None, token: str | None = None,
            config_env: Any | None = None) -> ManagementAPI:
    """Add the contract routes to ``app``. Returns the handler object (it holds the token). ``config_env``: see
    ``ManagementAPI.config_env``."""
    api = ManagementAPI(db, db_path, port, token or token_for(Path(db_path)), env_file, page)
    api.config_env = config_env
    api.pinger, api.on_change = gateway_pinger(app)
    gate = getattr(getattr(app, "gateway", None), "gate_message", None)
    if callable(gate):
        api.capped = gate
    app.route("GET", "/kiko/v1/status")(api.status)
    app.route("GET", "/kiko/v1/models")(api.models)
    app.route("GET", "/kiko/v1/models.xml")(api.models_xml)
    app.route("GET", "/kiko/v1/classes")(api.classes)
    app.route("POST", "/kiko/v1/models/{name}/class")(api.set_class)
    app.route("POST", "/kiko/v1/models/{name}/roles")(api.set_roles)
    app.route("POST", "/kiko/v1/models/{name}/enabled")(api.set_enabled)
    app.route("POST", "/kiko/v1/models/{name}/ping")(api.ping)
    app.route("POST", "/kiko/v1/models/{name}/key_ref")(api.set_key_ref)
    app.route("GET", "/kiko/v1/export")(api.export)
    app.route("POST", "/kiko/v1/import")(api.import_)
    app.route("GET", "/kiko/v1/doctor")(api.doctor)
    app.route("GET", "/kiko/v1/keys")(api.keys)
    app.route("GET", "/kiko/v1/costs")(api.costs)
    app.route("GET", "/kiko/v1/logs")(api.logs)
    app.route("GET", "/kiko/v1/backends")(api.backends)
    app.route("POST", "/kiko/v1/backends")(api.create_backend)
    app.route("POST", "/kiko/v1/backends/{name}")(api.update_backend)
    app.route("POST", "/kiko/v1/backends/{name}/delete")(api.delete_backend)
    app.route("POST", "/kiko/v1/backends/{name}/test")(api.test_backend)
    app.route("POST", "/kiko/v1/backends/{name}/start")(api.start_backend)
    app.route("POST", "/kiko/v1/backends/{name}/stop")(api.stop_backend)
    app.route("POST", "/kiko/v1/models")(api.create_model)
    app.route("POST", "/kiko/v1/models/{name}")(api.update_model)
    app.route("POST", "/kiko/v1/models/{name}/delete")(api.delete_model)
    app.route("GET", "/kiko/v1/key_status")(api.key_status)
    app.route("GET", "/kiko/v1/accounts")(api.accounts)
    app.route("POST", "/kiko/v1/accounts/{vendor}/active")(api.set_account)
    return api
