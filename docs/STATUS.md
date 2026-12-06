# STATUS - docs (root files) and root README.md / CHANGELOG.md / TESTING.md

Purpose: user, install, design and test documentation for kiko. Sub-folders have their own STATUS.md.

State: partial
Evidence:
- 35 root docs; several describe the removed LiteLLM-era gateway or a pre-compile state of the trays.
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
- INSTALL-LINUX-DETAILS.md: partly stale. Right: `kiko install`, `kiko-lite.service`, KIKO_PORT. Stale: .deb name
  `kiko_0.3.0_all.deb` (build-deb.sh:9 is 0.3.0 but ships runtime lib 0.4.0); keys said to live under `service=/peterk`.
- install-mint.md: partly stale. Claims "13 pre-configured models" and a doctor output block that are not tied to
  the code; line 375 points to `docs/LINUX-INSTALL.md` and `docs/GITHUB-DEPLOY.md`, which are not in docs/ (they are
  in docs/gateway/). Longest of the three (382 lines) and the most duplicated.
- docs/gateway/LINUX-INSTALL.md: partly stale. Zip-based kiko-lite, no kikolib/tray; line 59 points to
  `docs/LINUX-KEYSTORE-TEST.md` (now docs/gateway/) and `tools/linux_keystore_check.py` (now
  gateway/tools/linux_keystore_check.py). Model ids (gemini-3.8-flash) unverified.
  All three: same goal (install on Mint), different method, no cross-links except README -> INSTALL-LINUX-DETAILS.
- BUILD.md:4 says GTK3 verified on Mint (6/6 tests); GUI-LAYER.md:3 says "written, never compiled" and
  tray/gtk3/README.md says untested: contradictory. BUILD-MATRIX.md not re-checked per row.
- STDLIB-2.md (proposal 2026-11-22, "not yet implemented"): partly stale; kikolib is published (tags v0.3.1/v0.3.2).
- KIKO-AND-CLI.md: Codex and Gemini sections duplicate docs/clients/ (see docs/clients/STATUS.md).
- openrouter-local-proxy.md, kikolib-review-beam.md, CLAUDE-CHAIN-WINDOWS.md, TEST-PLAN-*.md: not verified.
- TRAY-USER-GUIDE.md vs .bg.md: same length (302 lines), likely in sync; not diffed.

Duplicates / overlaps: Linux install x3; KIKO-AND-CLI vs docs/clients; docs/gateway/GITHUB-DEPLOY vs
PUBLISHING-KIKO-LITE/KIKOLIB.

Next steps:
1. Keep INSTALL.md + INSTALL-LINUX-DETAILS.md; fold install-mint.md and gateway/LINUX-INSTALL.md into them or mark them.
2. Fix cross-links (docs/gateway/ moves) and the .deb version/name.
3. Reconcile BUILD.md / GUI-LAYER.md / gtk3 README on whether GTK3 was ever run.

## Root files

README.md - partly stale
- Tray table lists `tray/tk/` twice (README.md Tray table) and omits `tray/wincore/` as its own row.
- Components omit `rust/`, `tools/`, `packaging/`; `embedded/` is called "plan only" but libkiko and
  kiko-wrt sources exist (embedded/README.md has the same stale claim).
- Upstream policy says native Gemini removal is "planned 0.4.0"; the gemini provider file is already deleted
  (commit cf56cb7), so "planned" is wrong in effect.
- .deb example uses `kiko_0.3.0_all.deb` (packaging/build-deb.sh:9) while the runtime lib is 0.4.0.
- Client list (README.md:31) omits OpenCode, which docs/clients/README.md indexes.

CHANGELOG.md - partly stale (99 lines, one "Unreleased" section)
- Lines 7-8: "release tags exist only for kikolib-v0.2.1 and pkgkit-v0.1.0". Real tags: kikolib-v0.2.0,
  v0.2.1, v0.3.1, v0.3.2, pkgkit-v0.1.0, three kiko-kit-* tags, backup-before-depath-20261126.
- No dated entry for kikolib 0.3.x releases; everything sits under "Unreleased (planned 0.4.0)".

TESTING.md - mostly accurate
- Suite table and options match tools/run_tests.py names. States Python 3.10+, but kikolib needs >=3.11
  (gateway/kikolib/pyproject.toml:20) and kiko-lite >=3.12.
- "Windows, macOS and Qt GUI layers are built only by win-tray.yml": that workflow builds Windows only.
- rust/, embedded/, qt6, mac, tqt3 are not covered by run_tests; TESTING.md does not say so.

test-results.txt - stale
- Written 2026-11-29 02:55 UTC at commit 54a9355; HEAD is 203 commits later. 1631 passed, 142 stale, ctest "not run here".

Audited: 2026-12-06, read-only; evidence = file:line / git log
