# STATUS - docs/design

Purpose: design notes for the kiko-lite gateway (backends, models exchange, runtime lib, OpenAI-only upstream, session auth).

State: partial
Evidence:
- 6 notes dated 2026-11-28 .. 2026-12-04; last touched 9617c3e 2026-12-04.

What works:
- backends-and-routing: header says phase 1 implemented; code has gateway/kiko_lite/backends.py, resolver.py - spot check only.
- models-keys-ping-exchange: implemented (kiko_lite/exchange.py, doctor.py exist, schema docs/schema/kiko-models.xsd).
- openai-only-upstream: implemented; providers/ no longer has gemini.py.
- kiko-runtime-lib: implemented (gateway/kiko_runtime_lib, __version__ 0.4.0).

Missing / known gaps:
- session-auth is "design only, parked" (2026-11-28-session-auth.md:3); no code. Marker is accurate.
- No design note carries a built/not built table beyond its first lines; later phases are not tracked.

Docs accuracy: partly stale
- 2026-12-04-lib-kiko.md calls `gateway/pyproject.toml` "a stale litellm-fork file"; that file is gone (dated plan, left as written).
- 2026-11-28-openai-only-upstream.md header says "design"; it is built. Mark as implemented.
- 2026-11-28-kiko-runtime-lib.md header says "design"; the library exists. Mark as implemented.
- backends-and-routing title says "(LiteLLM style)": naming only, not the old fork.

Duplicates / overlaps: docs/research/2026-11-28-openai-format-only.md is the research behind openai-only-upstream.

Next steps:
1. Change "Status:" lines of the built notes to "implemented <date>".
2. Fix the pyproject remark in lib-kiko.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added, file lists re-counted; other claims not re-verified)
