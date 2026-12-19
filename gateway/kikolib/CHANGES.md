# kikolib changes

## 0.5.1 - first published release with logstore

0.5.0 (tag `kikolib-v0.5.0`) was skipped and never published to PyPI, like 0.4.0; 0.5.1 is the first PyPI release with
`kikolib.logstore`. The library code is the 0.5.0 content; the 0.5.1 changes are the version, the pins that follow it
(installer `kikolib>=0.5.1,<0.6`, kiko-lite dependency) and test fixes found by the CI run on Linux, Windows and macOS.

## 0.5.0 - logstore

New package `kikolib.logstore`: `configure(app)` binds stdlib `logging` loggers to backends chosen only by a
`logs.ini` (lookup: path argument, `<APP>_LOGS_INI`, next to the program, the app's config folder, built-in
default). Backends: `sqlite` (logs.db, head/body tables, WAL, incremental vacuum), `file` (segments, never renamed,
one writer per name), `stderr`, `stdout`, `null`, `memory`. Every backend that owns disk space enforces
`retention_days` and `max_mb` (`keep = yes` is the only exception) and a log write never raises into the program.
Env overrides `<APP>_LOG_LEVEL`, `<APP>_LOG_ROUTE`; reload when logs.ini changes. `logstore.lookup` (`load_config`, `backend_path`, `current_segment`) finds the files a
route writes to, and `logstore.pruner()` is a small background pruner for a long-running program. Private by default
on POSIX: a new `logs.db` (and its -wal/-shm) is 0600, new log folders 0700, exports and the `logs.ini.bak` copy 0600.
Secret masking also covers `nvapi-...`, `gsk_...` and an `api-key:` header; an import refuses an archive that declares
more than 8 GiB in total. Additive: the only change to an existing module is `config.py`, where the kiko setting
`[logs] retention_days` is marked deprecated (no longer used) and the help of `store_text` now names `logs.ini`.

Job 2: `LogReader` (read API for a sqlite backend; read-only, falls back to `query_only` on a cleanly closed WAL
database), `python -m kikolib.logstore.cli` (show, check, where, routes, route, set, add-backend, remove, usage,
enforce, emit, export, import) with a line-preserving `logs.ini` writer (comments kept, validated before writing,
`.bak`, atomic replace), and the `logstore-1` exchange format (zip with manifest + one jsonl per UTC day; idempotent
import). Live sqlite rows carry no uid; import matches by uid or by content.

## 0.3.2 - new yaml_utils module; neutral wording

New module `yaml_utils`: a safe reader (`load`) and writer (`dump`) for the YAML subset config files use
(mappings, lists, scalars, quoted strings, comments, one-line flow collections, `|` / `>` block scalars), with
`YAMLError` carrying the line number. No eval, no tags or object construction, no anchors / aliases; size
(`max_chars`, default 128 Ki characters) and depth (`max_depth`, default 64) limits against hostile input, every
hostile case at the size limit parses or fails in well under a second. Typing follows PyYAML `safe_load` except
that dates / times and base-60 numbers stay strings. Additive: no existing behaviour changed (other modules
changed only in docstrings and how the secret-tool attribute string is built). kiko-lite still uses its private
`yaml_lite` for now.

Versioning note: a new module in a 0.x patch release. It adds API and breaks none, so it stays a patch release
under the versioning rule (user guide, "Versioning": while 0.x, only a minor release may break the public API).

README wording made neutral; references to private projects removed. A guard test keeps private project
words and local paths out of the package. Every keystore backend, including the `secret-tool` attribute, works
exactly as in 0.3.1.

## 0.3.1 - code-smell cleanup, no behaviour change

SonarQube findings fixed without changing behaviour or API: `logger.exception` instead of
`logger.error(..., exc_info=True)`; duplicated literals in `server` and `config` became module constants;
redundant exception classes dropped (`binascii.Error`, `BlockingIOError` were already caught as their
parents); unused `cur` in `tomlwrite._apply` and the unused `method` argument of the private `http._wrap`
removed; `sse` merges a nested `if`. Deliberate patterns (catching `BaseException` to release a connection
before raising a mapped error, interface signatures with unused arguments) carry a `NOSONAR` reason.

Packaging (no code change): the folder also carries `pyproject.toml` (hatchling, build-time only),
`README-PYPI.md` and `LICENSE`, so `pip install kikolib` from PyPI is possible; the wheel ships only the
modules, `README.md` and `CHANGES.md`. Copy-the-folder consumers are unaffected (re-run the manifest check
after re-copying). Publishing: `docs/PUBLISHING-KIKOLIB.md`.

## 0.3.0 - yaml_lite leaves kikolib

`yaml_lite` is removed from kikolib (a YAML reader does not belong in the shared base). kiko-lite keeps the
code as its own private module `kiko_lite/yaml_lite.py` (needed by `kiko import` of an old kiko.yaml and by
the models/keys exchange reader). Breaking for any consumer that does `from kikolib import yaml_lite`: it must
carry its own copy. No other module changed.
Considered and kept after checking consumers: websocket (used by spy), winhttp (Windows default; switch
`KIKO_HTTP_IMPL=stdlib`), dcop keystore backend (TDE), tomlwrite, server watchdog / RSS limit / drain.

## 0.2.1 - lingering close reads up to 1 MiB

`server.LINGER_BYTES` 64 KiB -> 1 MiB. A request rejected early (403/415/411) with a body larger than the cap
was closed with unread data, and on macOS (smaller loopback buffers) that RST destroyed the answer before the
client read it. The close is still bounded in time (1 s) and runs per connection thread.

## 0.2.0 - first pinned release

First release meant to be copied unmodified into other projects (see README, "How other projects take
kikolib"). Ships `SHA256SUMS`. Version 0.1.0 was an unreleased stamp and is ambiguous; do not use it.

Modules: config, dotenv, factory, http, keystore, logs, posix, retry, server, sse, tokens, tomlwrite,
websocket, winhttp, yaml_lite.
