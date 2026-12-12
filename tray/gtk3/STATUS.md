# STATUS - tray/gtk3

Purpose: Linux (GTK3, XApp or GtkStatusIcon) view of kiko-tray; controls the systemd user unit kiko-lite.

State: partial (builds in CI; ported late from win/, with gaps)
Evidence:
- `git log -1 -- tray/gtk3` = 5f903a4 2026-12-05 (docs); code: 56ee529 2026-12-05 "port Edit models, Add/Edit model
  and Export/Import from the Windows tray". 6 .c files, 2.2k lines (win/ has 3.9k).
- CI builds, runs ctest and checks the binary links GTK3: `.github/workflows/tests.yml:45-70`.
- A .deb is built by `packaging/build-tray-gtk3-deb.sh`.

What works:
- Same presenter menu, Edit models grid, Add/Edit/Delete and Export/Import/Doctor as win/ (`gtk_view.c:390-393`).
- Only the build is automated; the GUI was never driven by a test. I could not build here - not verified.

Missing / known gaps (against win/):
- No Delete key and no double-click on a row to open Edit (win_edit.c:803, :1136 have both). Edit/Delete need a click
  on the name first (`gtk_edit.c:302-306`).
- No start-command setting: unit name only (env KIKO_UNIT); win/ has ini + env command. No config file at all.
- No per-monitor DPI handling; only 200% scaling was looked at (README, Limits).
- Key store: starts seahorse only (`gtk_view.c:209-217`, `gtk_model.c:261`).
- No translation; Wayland and GNOME Shell untested.

Docs accuracy: partly stale
- README, BUILD.md, BUILD-MATRIX and GUI-LAYER now agree (0.4.0): supported; icon, menu and dialogs ran on Mint 22.3;
  the Edit models / Export windows are built in CI but not yet walked through by hand (`docs/TEST-PLAN-MINT.md`).
- README says 7 ctest tests; CMake has 10 (`CMakeLists.txt:176`).

Duplicates / overlaps: tqt3 and qt6 (experimental) do the same on
other desktops.

Next steps:
1. Walk TEST-PLAN-MINT.md and make the three docs agree.
2. Close the win/ gaps: Delete key, double-click edit.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Providers screen (2026-12-12): the shared core (`tray/common/kt_backend_form.c`, `kt_backend_ops.c`, presenter events `on_prov_*`, view hooks `show_providers` + `providers_done`) now supports it; this port has no view for it yet (the Windows view `tray/win/win_providers.c` is the reference). The menu item appears as soon as the view sets both hooks.
