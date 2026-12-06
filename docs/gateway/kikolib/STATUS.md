# STATUS - docs/gateway/kikolib

Purpose: user guide (Markdown, HTML, PDF) and a module/dependency inventory for kikolib.

State: partial (guide current, INVENTORY dead)
Evidence:
- `git log -1 -- docs/gateway/kikolib`: 1e9f5de 2026-11-29 "kikolib 0.3.2: yaml_utils audit fixes".
- USER-GUIDE.* regenerated 2026-11-29 18:09-18:10; INVENTORY.md untouched since 2026-11-24 (content dated 2026-10-28).

What works:
- `python -I tools/kikolib_guide.py check` -> rc 0: demo blocks match `gateway/demos/kikolib/`, HTML equals the build of the Markdown.
- Guide states version 0.3.2 (USER-GUIDE.md:6) and lists websocket (line 48); matches `kikolib.__version__`.
- PDF freshness is not covered by `check`; only the timestamp (one minute after the HTML) was seen.

Missing / known gaps:
- INVENTORY.md describes the LiteLLM-fork proxy (FastAPI, version 0.2.0, branch kiko-main, HEAD 9997220,
  "227 passed") and which packages kikolib should replace. That plan is over; it matches no current code.
- The guide does not explain the kiko-lite wheel vs PyPI split or the Windows/.deb version difference.

Docs accuracy: partly stale
- USER-GUIDE: accurate against code and demos (versioning section USER-GUIDE.md:301-311 matches CHANGES.md and tags v0.3.1/v0.3.2).
- INVENTORY.md: wrong for today; it proposes `crypto.py` and `jsonschema_lite.py` modules, which the kikolib README
  says were removed, and a `yaml_lite.py` that now lives in kiko_lite.

Duplicates / overlaps: the guide's code blocks duplicate the demos on purpose (the sync tool keeps them equal).

Next steps:
1. Mark INVENTORY.md "historical (2026-10-28)" or move it to docs/research/ (not hash-checked).
2. Make `check` cover the PDF (or regenerate it in CI).

Audited: 2026-12-06, read-only; evidence = file:line / git log
