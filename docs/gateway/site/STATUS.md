# STATUS - docs/gateway/site

Purpose: English and Bulgarian site pages (README, ARCHITECTURE, CODE-TOUR, MODEL-CLASSES, NUMBERS, ROADMAP) built to html/ by build_site.py.

State: partial
Evidence:
- en/ and bg/ have six files each; html/ holds generated copies (not edited by hand). Last change d5ac758 2026-11-28.

What works:
- ARCHITECTURE and CODE-TOUR have equal line counts in en and bg (223 / 261): likely in sync, not diffed.
- build_site.py not run (it writes html/).

Missing / known gaps:
- bg/README.md is 63 lines vs en/README.md 179; bg/MODEL-CLASSES.md 136 vs 172; bg/ROADMAP 74 vs 76: bg copies are out of sync.
- NUMBERS.md (en and bg) compares kiko-lite with "kiko-full (LiteLLM)" (en/NUMBERS.md:3): a comparison to a fork
  that is no longer in the repo; figures are old measurements.

Docs accuracy: partly stale
- en/README.md has 2 LiteLLM mentions; ARCHITECTURE/CODE-TOUR/MODEL-CLASSES have none (checked by search).
- html/ may predate the 2026-11-28 edits; not regenerated here.

Duplicates / overlaps: none (the LiteLLM-era dev page was removed in 0.4.0).

Next steps:
1. Translate the missing parts of bg/README.md and bg/MODEL-CLASSES.md (translator task).
2. Label NUMBERS as historical, or re-measure.
3. Rebuild html/ after edits.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added, file lists re-counted; other claims not re-verified)
