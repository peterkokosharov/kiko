# STATUS - gateway/examples

Purpose: the smallest complete program built on `kiko_runtime_lib` (a whole kiko in a few lines).

State: done
Evidence:
- `git log -1 -- gateway/examples` = 4047a02 2026-11-28 "kiko_runtime_lib: assembly library ..."
- one file, `assemble_kiko.py` (16 lines): `Server(Config.from_args()).serve_forever()` with a `ConfigError` exit
  (`assemble_kiko.py:11-15`)

What works:
- Matches the API in `kiko_runtime_lib/__init__.py:28-35` (Config, ConfigError, Server are exported).
  Referenced by `kiko_runtime_lib/README.md:19`. Not run here (it would start a server); the same path is covered by
  `tests/kiko/test_kiko_runtime_lib_server.py`.

Missing / known gaps:
- Only one example; no embedded-use example (`Server.start()` / `srv.client()`), which the README shows only as
  snippets (`kiko_runtime_lib/README.md:22-27`).
- Header lacks a copyright line (`assemble_kiko.py:2` has SPDX + Author only; other files have `Copyright (c)`).

Docs accuracy: accurate (usage line `--home --port --no-auth --claude-cli` matches `Config.from_args`; not verified
against every option).

Duplicates / overlaps: `python -m kiko_lite serve` does the same through the legacy home rule.

Next steps:
1. Add a second example for the embedded case if people ask for it.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README/STATUS pass; docs re-read against file lists, code not re-run)
