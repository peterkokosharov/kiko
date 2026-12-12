# STATUS - docs/gateway/kikolib

Purpose: user guide (Markdown, HTML, PDF) for kikolib.

State: done (guide current; the dead INVENTORY.md was removed in 0.4.0)
Evidence:
- `git log -1 -- docs/gateway/kikolib`: 1e9f5de 2026-11-29 "kikolib 0.3.2: yaml_utils audit fixes".
- USER-GUIDE.md changed 2026-12-06 (one line on kikolib 0.4.0); HTML and PDF rebuilt with tools/kikolib_guide.py.

What works:
- `python -I tools/kikolib_guide.py check` -> rc 0: demo blocks match `gateway/demos/kikolib/`, HTML equals the build of the Markdown.
- Guide states version 0.3.2 (USER-GUIDE.md:6) and lists websocket (line 48); matches `kikolib.__version__`.
- PDF freshness is not covered by `check`; only the timestamp (one minute after the HTML) was seen.

Missing / known gaps:
- The guide does not explain the kiko-lite wheel vs PyPI split or the Windows/.deb version difference.

Docs accuracy: accurate
- USER-GUIDE "Versioning" says kikolib stays 0.3.2 and that 0.4.0 will come with a native Rust version of some components,
  usable on Linux and FreeBSD through the native variant.
- USER-GUIDE: accurate against code and demos (versioning section USER-GUIDE.md:301-311 matches CHANGES.md and tags v0.3.1/v0.3.2).

Duplicates / overlaps: the guide's code blocks duplicate the demos on purpose (the sync tool keeps them equal).

Next steps:
1. Make `check` cover the PDF (or regenerate it in CI).

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added, file lists re-counted; other claims not re-verified)
