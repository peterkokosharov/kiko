# STATUS - tray/tqt3

Purpose: TDE (Trinity) kicker panel applet in TQt3 (Q4OS / Linux Mint with Trinity); separate CMake project.

State: experimental, NOT READY to freeze (independent Opus review 2026-12-12: 6 HIGH, 12 MEDIUM, 14 LOW)
Last checked: 2026-12-12 (docs, sources, CMake read; the review read the code too; nothing built or run here)
Review: [`docs/review-2026-12-12.md`](docs/review-2026-12-12.md)

Evidence:
- Its own commits of 2026-12-11 (`b813b54` "repair build", `ba34ab2` "fix applet link deps", `e21340c`) and the
  screenshots say the applet was built and run on a TDE desktop once. Toolchain versions were not recorded.
- The screenshots in `docs/tray/tqt3.md` come from `tests/test_panels_app.cpp` (a separate copy of the dialog code),
  not from the live applet; they hide the applet's Keys and Logs bugs (H1, H2).
- Tests: they do NOT build in the current tree (review H6). The earlier claims "4/4" and "2/2 passed" cannot hold
  for the current code (`test_models_panel` predates the model dialog of `e21340c`). Treat all test claims as not verified.
- WSL: could not be checked here (the guard denied `wsl`); a TQt3 toolchain there is not verified.

Open work - HIGH (details in the review):
- H1 `kiko_applet.cpp:336`: the Keys dialog always says "present" (wrong answer about secrets configuration).
- H2 "Show Logs" opens the YAML config path as the SQLite database (`kiko_applet.cpp:507`, default path set at :192).
- H3 the log panel opens the gateway database read-write and sets WAL (`kiko_log_panel.cpp:148-158`); use read-only or `/kiko/v1/logs`.
- H4 `~KikoApplet()` stops `kiko-lite.service`: removing the applet or `dcop kicker kicker restart` stops the gateway.
- H5 blocking `popen`/systemctl and HTTP calls run on kicker's UI thread and can freeze the whole panel.
- H6 tests cannot compile or link (`test_state_machine.cpp` uses a non-existent C API; missing moc and
  `kiko_model_dialog.cpp` in test targets; no `add_test`).
Recommended direction (review): route all menu items through the shared presenter instead of hand-coded dialogs;
this also gives Export / Import / Doctor (currently a text placeholder, `kiko_applet.cpp:435`).

Open work - MEDIUM/LOW: see the review (contract error texts, Start/Stop never enabled/disabled, dialog leaks,
tooltip leak, wrong-model force-delete, port/unit configuration, stale token, dead code, code size, icon from systemd
instead of `/health`, mojibake, headers). Docs mismatches: applet is named `kiko_applet` / "kiko Proxy" (not
`kiko-tray-tqt`); `kiko_models_panel.*` still say "UNVERIFIED"; `README.bg-latin.md` is older than README.md;
`compat_headers/` holds 326 committed forwarding headers; `tests/test_info_dialogs_app.cpp` is built by no target.

Next steps (owner's Linux agent): fix H1-H6, build and run once on Q4OS (runbook in README.md), record toolchain
versions here, then re-review and freeze. No C++ was changed in this documentation pass.

Providers screen (2026-12-12): the shared core (`tray/common/kt_backend_form.c`, `kt_backend_ops.c`, presenter events `on_prov_*`, view hooks `show_providers` + `providers_done`) now supports it; this port has no view for it yet (the Windows view `tray/win/win_providers.c` is the reference). The menu item appears as soon as the view sets both hooks.
