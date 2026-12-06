# STATUS - tray/qt6

Purpose: Qt6 (Qt5 fallback) Widgets view of kiko-tray for KDE Plasma (QSystemTrayIcon).

State: experimental (written without a compiler, never built)
Evidence:
- `git log -1 -- tray/qt6` = 3fb9ad9 2026-11-28 "Edit models window ... not compiled yet". 5 files, 654 lines.
- `tray/CMakeLists.txt:147` "UNVERIFIED: written without a compiler"; BUILD-MATRIX row "unverified".
- No CI job: tests.yml builds GTK3 only, win-tray.yml Windows only.

What works:
- Nothing verified. Service control through `systemctl --user` (qt_host.cpp:22-23); key opener "Open KDE Wallet"
  (`qt_view.cpp:239`).

Missing / known gaps:
- No Export / Import: `qt_view.cpp:250` sets only `show_models_edit`.
- No Add/Edit/Delete model (no `model_done` hook).
- README.md (added in 0.4.0) says "experimental"; no tests; not part of run_tests.

Docs accuracy: partly stale
- BUILD-MATRIX "unverified" is accurate. `docs/GUI-LAYER.md:128` calls it `native/qt`; `docs/GUI-LAYER.md:101`
  says "no Q_OBJECT".

Duplicates / overlaps: gtk3 (same C core, other toolkit); the GTK tray also shows in KDE via the legacy protocol.

Next steps:
1. Build once with `tray/tools/build-plasma.sh`, fix compile errors, add a CI job; else mark the folder experimental.

Audited: 2026-12-06, read-only; evidence = file:line / git log
