# STATUS - docs (root files) and root README.md / CHANGELOG.md / TESTING.md

Purpose: user, install, design and test documentation for kiko. Sub-folders have their own STATUS.md.

State: partial
Evidence:
- 24 root files (counted 2026-12-12; this line said 35); several describe the removed LiteLLM-era gateway or a pre-compile state of the trays.
- `git log -1` on docs/design: 9617c3e 2026-12-04; HEAD is 203 commits after the checked-in test run.

What works:
- INSTALL.md, WINDOWS-PORTABLE-INSTALL.md, API-CONTRACT.md, MODELS.md: names and paths spot-checked against
  tools/win, tray/tools/kiko and gateway/kiko_lite - not verified by running.

Missing / known gaps:
- Three overlapping Linux install docs (see below).
- No .bg.md for WINDOWS-PORTABLE-INSTALL.md (CHANGELOG.md:21 says so).
- REVIEW-NOTES.md is a 2026-11-24 review in Bulgarian whose header names an AI model as author (REVIEW-NOTES.md:2);
  the findings are a snapshot, not a current state.

Docs accuracy: partly stale
Per doc:
- INSTALL.md: accurate in structure (one procedure, Windows first). Not run end to end.
- INSTALL-LINUX-DETAILS.md: .deb name is now `kiko_0.4.0_all.deb` (matches build-deb.sh). Still stale: (fixed 2026-12-06: the key-store text is now neutral).
- install-mint.md: partly stale. Claims "13 pre-configured models" and a doctor output block that are not tied to
  the code; line 375 points to `docs/LINUX-INSTALL.md` and `docs/GITHUB-DEPLOY.md`, which are not in docs/ (they are
  in docs/gateway/). Longest of the three (382 lines) and the most duplicated.
- docs/gateway/LINUX-INSTALL.md: partly stale. Zip-based kiko-lite, no kikolib/tray; line 59 points to
  `docs/LINUX-KEYSTORE-TEST.md` (now docs/gateway/) and `tools/linux_keystore_check.py` (now
  gateway/tools/linux_keystore_check.py). Model ids (gemini-3.8-flash) unverified.
  All three: same goal (install on Mint), different method, no cross-links except README -> INSTALL-LINUX-DETAILS.
- BUILD.md, BUILD-MATRIX.md, GUI-LAYER.md and tray/gtk3/README.md agree since 0.4.0 (gtk3 supported; qt6/mac/tqt3
  experimental). BUILD.md no longer has the "Python tray manifests" passage (pyproject/installer.cfg are gone).
- STDLIB-2.md (proposal 2026-11-22, "not yet implemented"): partly stale; kikolib is published (tags v0.3.1/v0.3.2).
- KIKO-AND-CLI.md: Codex and Gemini sections duplicate docs/clients/ (see docs/clients/STATUS.md).
- openrouter-local-proxy.md, kikolib-review-beam.md, CLAUDE-CHAIN-WINDOWS.md, TEST-PLAN-*.md: not verified.
- docs/tray/windows.md vs windows.bg.md (moved from docs/): same length (302 lines), likely in sync; not diffed.

Duplicates / overlaps: Linux install x3; KIKO-AND-CLI vs docs/clients; docs/gateway/GITHUB-DEPLOY vs
PUBLISHING-KIKO-LITE/KIKOLIB.

Next steps:
1. Keep INSTALL.md + INSTALL-LINUX-DETAILS.md; fold install-mint.md and gateway/LINUX-INSTALL.md into them or mark them.
2. Fix cross-links (docs/gateway/ moves) and the .deb version/name.
3. (done in 0.4.0) BUILD.md / GUI-LAYER.md / gtk3 README agree on the GTK3 status.

## Root files

README.md - accurate (0.4.0 pass)
- Has a "What is in 0.4.0" section (supported / experimental), the tray table with a status column and the 0.4.0 .deb names.
- Client list (README.md:31) omits OpenCode, which docs/clients/README.md indexes.

CHANGELOG.md - accurate (0.4.0 pass)
- Opens with a "0.4.0" section (removals, versions, docs); the older entries sit under it. Library tags are listed.

TESTING.md - accurate (0.4.0 pass)
- Python 3.12+; no "stale" bucket; says the Windows tray is the only CI-built tray and qt6/mac/tqt3 are experimental.
- rust/, embedded/, qt6, mac, tqt3 are not covered by run_tests; TESTING.md does not say so explicitly.

test-results.txt - removed from the repo 2026-12-06; `tools/run_tests.py` writes it locally (ignored by git).

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added, file lists re-counted; other claims not re-verified)
