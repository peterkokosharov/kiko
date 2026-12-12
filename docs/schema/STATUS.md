# STATUS - docs/schema

Purpose: XSD for the kiko models exchange file (format version 1 plus two optional elements).

State: done
Evidence:
- kiko-models.xsd referenced by docs/API-CONTRACT.md:55,101 and docs/design/2026-11-28-kiko-models-keys-ping-exchange.md:79; reader/writer in gateway/kiko_lite/exchange.py.

What works:
- Used by the export/import code path; no test run to validate sample files against the XSD (not verified).

Missing / known gaps:
- No schema for the YAML form.

Docs accuracy: accurate (not verified against exchange.py element by element)

Duplicates / overlaps: none found.

Next steps:
1. Add a test that validates an exported file against the XSD (stdlib has no XSD validator; dev-only tool).

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added, file lists re-counted; other claims not re-verified)
