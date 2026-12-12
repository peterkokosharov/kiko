# STATUS - docs/research

Purpose: Point-in-time research (2026-11-28) on whether kiko can drop native provider adapters and keep only the chat-completions format upstream.

State: stale
Evidence: `git log -1 --format='%h %ad %s' cf56cb7`: "kiko-lite: upstream = OpenAI chat completions only; native Gemini adapter removed" (2026-11-28)
- `git ls-files gateway/kiko_lite/providers`: only __init__.py, openai_compat.py, quirks.py (no gemini.py)
- docs/research/2026-11-28-openai-format-only.md:135 still lists providers/gemini.py (468 lines) as present

What works:
- Single dated analysis; verdict in section 1 (:9) - not verified (external provider facts, fetched 2026-11-28, not re-checked)
- providers/openai_compat.py cited at :15 - verified by git ls-files (exists)
- gemini_front.py cited at :140 - verified: exists, 336 lines (research says 329)
- Gemini routes app.py:1215-1218 - verified in code; not run live

Missing / known gaps:
- Status line (:3) says "no code changed"; the removal landed in cf56cb7 and the doc was not updated
- Author line (:3) names an AI model as author, against the public-text rule
- Section 5 (:130-145) and refactor plan (:166-182) are not marked as done

Docs accuracy: partly stale
- :135 "providers/gemini.py removable" vs file already deleted in cf56cb7 - stale
- :140 "gemini_front.py (329 lines)" vs 336 lines now - minor drift
- :15 "kiko already runs these through providers/openai_compat.py" vs file present - accurate

Duplicates / overlaps: docs/design/2026-11-28-openai-only-upstream.md records the same decision and the refactor steps now applied; this file is its input.

Next steps:
1. Add a one-line header: "Input to docs/design/2026-11-28-openai-only-upstream.md; executed in cf56cb7" (owner to approve wording).
2. Remove the model name from the author line at :3 (public repo; owner to approve).
3. Keep the file as history; do not update its numbers.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added, file lists re-counted; other claims not re-verified)
