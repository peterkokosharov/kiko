# STATUS - docs/gateway/diagrams

Purpose: six Mermaid diagrams (.mmd) with rendered .svg: architecture, auth, prepare flow, routes, billing, monthly cap.

State: stale
Evidence:
- 01, 03, 04, 05, 06 mention LiteLLM (01-architecture.mmd:5, 03-prepare-flow.mmd:6-7, 04-routes.mmd:28, 05-billing.mmd:3, 06-monthly-cap.mmd:4).

What works:
- 02-auth-flow: no LiteLLM terms; not compared with code.

Missing / known gaps:
- No diagram of the current design (kiko_lite, backends, resolver, OpenAI-only upstream).

Docs accuracy: wrong for 01, 03-06; unknown for 02
- They show `litellm.acompletion` / `anthropic_messages` as the upstream layer; kiko_lite calls providers directly
  (gateway/kiko_lite/providers/openai_compat.py).

Duplicates / overlaps: same drawings are embedded in docs/gateway/dev/index.html.

Next steps:
1. Redraw 01, 03, 04 for kiko_lite or label all as historical.
2. Regenerate svg from mmd after any change.

Audited: 2026-12-06, read-only; evidence = file:line / git log
