<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# gateway/kiko_lite (sidecar README; the folder holds only code)

The stdlib-only gateway. Entry points: `python -m kiko_lite` (`__main__.py` -> `cli.py`) and `app.py` (HTTP server).

| Module group | What |
|---|---|
| `app.py`, `chat_front.py`, `responses_front.py`, `gemini_front.py` | HTTP routes and the API fronts |
| `resolver.py`, `backends.py`, `backend_probe.py`, `request_check.py`, `toolshim.py` | routing, failover, validation |
| `providers/` | OpenAI-compatible upstream adapter and per-provider quirks |
| `db.py`, `db_schema.py`, `catalog_xml.py`, `prices.py`, `exchange.py` | SQLite model table, billing log, XML catalog |
| `purge.py` | `kiko purge-logs [--days N] [--no-vacuum] [--db PATH]`: manual cleanup of the stored text (`responses`, never `billing`), then VACUUM (batched deletes are safe while the proxy runs; the VACUUM locks the db for a while, so run the first big purge with the proxy stopped); also the automatic loop for `[logs] log_retention_days` (default 2, 0 = off; start + every 6 h; frees space with `incremental_vacuum`) |
| `management.py`, `model_api.py`, `keys.py`, `launchers.py`, `doctor.py`, `health.py`, `ui.py` | management API for trays, keys, status page |
| `writers.py`, `yaml_lite.py`, `cli_parser.py` | config writers, small YAML reader, CLI parsing |

Test, from `gateway/` (repo root and `gateway/` on `PYTHONPATH`, separator `;` on Windows):
`python -m pytest tests/kiko -q -k kiko_lite -p no:cacheprovider`. Green = exit 0, no failures (some skips are normal).
Red: rerun the single failing file; `test_kiko_lite_failover` takes about 67 s, slow is not hung. The full suite was run
today by the coordinator (see `tests.README.md`, `tests/STATUS.md`). State: `kiko_lite.STATUS.md`.
