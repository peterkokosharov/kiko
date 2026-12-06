# STATUS - docs/gateway/dev

Purpose: one HTML developer guide (index.html) to the gateway internals.

State: stale
Evidence:
- index.html:203 "through litellm"; :484-504 list `litellm/proxy/kiko_server.py`, `kiko_sqlite_logger.py`, `user_api_key_auth.py`, `litellm_settings`.

What works:
- Nothing checked against code is still true: the listed files are not in the tree.

Missing / known gaps:
- No replacement for the stdlib gateway.

Docs accuracy: wrong
- 13 LiteLLM mentions, 3 FastAPI; sequence and route diagrams (:261-273, :390-392) show litellm calls.

Duplicates / overlaps: docs/gateway/DEV.md (same content in Markdown).

Next steps:
1. Mark as historical (LiteLLM-era) or delete together with DEV.md after the owner agrees.

Audited: 2026-12-06, read-only; evidence = file:line / git log
