# STATUS - web/static

Purpose: the only static assets of the web admin UI: live.js (live request log) and style.css.

State: done (small, unchanged since the initial commit)
Evidence:
- git log -1 -- web/static: 6f0290e 2026-11-09 chore: initial monorepo
- live.js 26 lines (EventSource, textContent only), style.css 41 lines

What works:
- Served by web/ui.py (static file route); not verified by running the page.

Missing / known gaps:
- Not shipped in any package (see web/STATUS.md).

Docs accuracy: accurate
- web/README.md describes live.js as the only JavaScript, matching the folder.

Duplicates / overlaps: spy/ has its own page script and CSS (served as /app.js, /app.css from spy/ui.py).

Next steps:
1. None until the packaging decision for web/ is made.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added; file sizes re-counted (26 + 41 lines); not viewed in a browser)
