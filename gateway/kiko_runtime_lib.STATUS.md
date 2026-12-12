# STATUS - gateway/kiko_runtime_lib (sidecar; the folder is shipped in the wheel, zip and .deb)

Purpose: the library a kiko is assembled from (Config, Server, Gateway, run, Claude CLI backend supervisor),
standard library only, on top of kiko_lite and kikolib.

State: done (new code, README current)
Evidence:
- `git log -1 -- gateway/kiko_runtime_lib` = a813e0a 2026-12-04; created 2026-11-28 (4047a02)
- 7 modules, 1637 lines; `__version__ = "0.4.0"` at `__init__.py:35`; `__all__` lists 11 public names (`:32-34`)

What works:
- Public API in `__init__.py` equals the README examples (Config/Server/run/Gateway).
- Tests: `tests/kiko/test_kiko_runtime_lib.py`, `_server.py`, `_audit.py`; also `test_lib_kiko_e2e.py` builds the
  wheel and runs the README examples (`tools/kiko_lite_smoke.py`). Result of the three runtime_lib files: see
  gateway/tests/STATUS.md (per-file run on 2026-12-06).
- Home rule (no `~/.kiko` unless `legacy=True`) described in `README.md:42-75` and `__init__.py:19-20`.

Missing / known gaps:
- `server.py` is 524 lines (limit 500, allow-listed in `tests/kiko/test_code_shape.py:58`); two functions take
  more than 7 parameters (`backend.py` `BackendProcess.__init__` 11, `gateway.py` `Gateway.from_config` 8).
- The Claude CLI backend depends on a script from a separate sibling repository
  (`backend.py:4`, `supervisor.py:111-116` expects `<app>/gateway/scripts/claude_cli_gateway.py` or `KIKO_CGW_SCRIPT`);
  this repo does not contain it, so that path cannot be tested here (fake script only).
- `README.md:21` mentions embedding in another named product; harmless but couples the text to it.
- Version 0.4.0 here vs `packaging/build-deb.sh:9` (.deb 0.3.0) and CHANGELOG "Unreleased (planned 0.4.0)".
- Headers mix `# Copyright (c)` lines (`__init__.py:2`) and `Author:` lines (README); fine, but not uniform.

Docs accuracy: accurate - README sections (assemble, home rule, Config, Server, in-process chat, Tests) match the
modules; design note `docs/design/2026-11-28-kiko-runtime-lib.md` exists (not re-read in full).

Duplicates / overlaps: `python -m kiko_lite serve` is built on this library (`cli.py`, `Config.from_namespace(...,
legacy=True)`); `kiko_lite/cli_parser.py` and `Config.build_parser` (`config.py:336`) both define CLI options
(not compared option by option). The native Rust kernel in `rust/` is a separate track; this library does not
call it.

Next steps:
1. Split `server.py` below 500 lines. 2. Move the Claude CLI script dependency into this repo or document the
   contract in the README. 3. Decide the 0.4.0 release (deb version, CHANGELOG).

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README/STATUS pass; docs re-read against file lists, code not re-run)
