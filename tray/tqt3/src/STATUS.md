# STATUS - tray/tqt3/src

Purpose: sources of the TQt3 kicker applet.

State: partial / experimental
Last checked: 2026-12-12 (file list and line counts only; not built here)

Evidence:
- Files: kiko_applet (598 + 92 lines), kiko_process (193 + 64), kiko_log_panel (400 + 108), kiko_models_panel
  (590 + 151), kiko_model_dialog (273 + 71). Last commit touching src: `e21340c` 2026-12-11.
- All five `.cpp` files are listed in `../CMakeLists.txt` (`APPLET_SOURCES`), with moc for each header.

Works (per commits/docs, not verified by me): built and loaded in kicker on 2026-12-11.

Open items:
- `onExchange()` (kiko_applet.cpp:435) is a placeholder.
- `kiko_process.cpp` and `kiko_log_panel.cpp` duplicate what the shared presenter does.
- No TODO/FIXME markers found in src.
