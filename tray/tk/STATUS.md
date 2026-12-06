# STATUS - tray/tk

Purpose: stdlib-only Tk 9 tray for Windows: window with panel tabs, models edit, key/ping, export/import wizard,
system-tray icon via `tk systray`.

State: done (for its scope)
Evidence:
- git log -1: 1f6af42 2026-11-29 "tk tray: App.__init__ builds its window in _build_window (71 -> 49 lines), no behaviour change"
- About 3,000 lines in 15 modules (app.py 561, backendsui.py 367, checkdrop.py 322, wizard.py 288).
- Installer target tray-tk: tools/win/install.py:258, 341; docs/INSTALL.md:35 (step 8) recommends it.

What works:
- It is the tray users get from the Windows installer by default: stdlib only, no download (docs/INSTALL.md:35;
  the native exe needs the CI artifact win-kiko-tray.zip, INSTALL.md:37).
- Shares logic with tray/wincore (tray/tk/__main__.py:20-26 finds kiko_tray_core next to it or in the repo).
- More features than tray/python: Edit models, backends panel, Export/Import/Doctor wizard.
- Tests: 85 test functions in 9 files. Not run by me: test_app_* open real Tk windows - not verified.

Missing / known gaps:
- Needs Python 3.14 with Tk 9 for the tray icon; with Tk 8.6 only a window (README).
- icons.py is generated (tools/build_tk_icons.py); `--check` not run.
- Mirror of kiko_lite.db.fmt_tokens in model.py is a copy, can drift.

Docs accuracy: partly stale
- README "What is here" is a few very long bullets (edit.py bullet ~1,400 characters), hard to read.
- backendsui.py and backendsview.py (Backends panel, added 2026-11-28) are not in the README file list.
- Feature descriptions that were checked (checkdrop, exchange, keydialog, modelinfo) match modules and tests.

Duplicates / overlaps: tray/wincore (shared on purpose); tray/win native trays implement the same screens in C.

Next steps:
1. Add backendsui.py / backendsview.py to the README and split the long bullets.
2. Run the Tk tests on a Windows desktop and record the result.

Audited: 2026-12-06, read-only; evidence = file:line / git log
