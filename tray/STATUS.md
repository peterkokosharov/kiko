# STATUS - tray (root)

Purpose: desktop tray front-ends for the kiko gateway. One native C core (`common/`) plus one thin view per
platform (`win`, `gtk3`, `qt6`, `mac`, `tqt3`), and separate Python trays (`python`, `tk`, `wincore`; own STATUS files).

State: partial (Windows is the reference; gtk3 follows; three ports never built)
Evidence:
- `git log -1 -- tray` = 5f903a4 2026-12-05; CMake last changed 56ee529 2026-12-05 (gtk3 port).
- `tray/CMakeLists.txt` picks win / mac / gtk (default) / qt by platform; tqt3 is a separate project.
- CI: `tests.yml:45-70` builds + ctests gtk3 (Linux); `win-tray.yml` builds win + ctests the core (win-tray.yml:31). Nothing builds qt6, mac, tqt3.

Feature matrix (W = win/, G = gtk3/, Q = qt6/, M = mac/, T = tqt3/; yes / no / - = n/a; checked in code, not run)
| Feature | W | G | Q | M | T |
|---|---|---|---|---|---|
| Menu from shared presenter (Start/Stop/Restart, Status, Logs, Models, Classes, Keys, Costs, Settings, About, Quit) | yes | yes | yes | yes | own menu (applet) |
| Export / Import menu item (`show_exchange`) | yes | yes | no | no | no |
| Doctor (in the Export/Import window) | yes | yes | no | no | no |
| Edit models window: Enabled, Roles, Key, Status, Ping, Ping all, Save/Cancel | yes | yes | yes* | yes* | yes* |
| Add model / Edit model form (name + backend list, key NAME check) | yes | yes | no | no | no |
| Delete model (last-of-role confirm) | yes | yes | no | no | no |
| Search box in Edit models | yes | yes | no | no | no |
| Delete key, double-click row to edit | yes | no | no | no | no |
| Models names/providers: model form "Name" + "Backend" drop-down | yes (win_model.c) | yes (gtk_model.c) | no | no | no |
| Key store opener | Credential Manager | seahorse | KDE Wallet | Keychain Access | -|
| Service control | configured command (ini/env), job object | systemctl --user kiko-lite | same | launchctl | own systemctl code |
| Single instance | mutex | flock | yes | yes | - |
| Per-monitor DPI | manifest | no | - | - | - |
| Autostart | no | no | no | no | no |
| Copy token to clipboard | no | no | no | no | no |
| Built by CI | yes | yes (+ctest) | no | no | no |
| Tests | ctest core | ctest core | none | none | own, not in CI |
(* never compiled; "not compiled yet" in the last commits 3fb9ad9, 4c579f5, 7f7dd0b.)

Exact gtk3 gaps against win/ (ported 2026-12-05, 56ee529):
1. No Delete key, no double-click to edit (win_edit.c:803, :1136; gtk needs a name click, gtk_edit.c:302-306).
2. No start-command setting or ini; env KIKO_UNIT only; port/token from env (`gtk3/README.md`, Configuration).
3. No per-monitor DPI handling; only 200% looked at.
4. Key store is "open seahorse" only; the model dialog cannot add a key.
5. No automated test of the GTK layer; docs disagree whether it ran (README untested vs BUILD.md "verified 6/6").
6. gtk3/docs/GTK3-TRAY.md has nothing on the three new windows.

Old root files (all dead or duplicate):
- `kiko_tray_linux.c` (195 lines, GtkStatusIcon, own `g_kiko_pid`): duplicate of gtk3/; last change 6f0290e
  (initial import 2026-11-09); referenced by nothing (grep) except its own comment; not in CMake.
- `kiko_tray.py` does `from tray.app import KikoTray` (module is `tray/python/app.py`); `pyproject.toml:20` wheel
  includes only `kiko_tray.py`, so the wheel cannot run. `installer.cfg`, `kiko_build_tray.py` (version 0.1.0)
  belong to that scaffold. All last changed e09efb4/6f0290e. `tools/win/STATUS.md` records the same finding.

What works:
- Windows CI build and Linux CI build + core ctest are green by design (not re-run here: no cmake or compiler).

Missing / known gaps:
- qt6, mac, tqt3 never built; no Export/Import or model form there; no CI.
- No autostart and no copy-token in any native port.
- tqt3 has its own service control and reads SQLite directly (second code path).

Docs accuracy: partly stale
- Root README tray table lists `tray/tk/` twice and omits `tray/wincore/`.
- `docs/BUILD.md:4` "6/6 tests" vs 10 registered (`CMakeLists.txt:176`); `docs/GUI-LAYER.md:100` "not compiled" for gtk3;
  `docs/GUI-LAYER.md:128` paths `native/*`.
- `docs/BUILD-MATRIX.md` says "five thin platform clients", but the Edit/Export features were added after its rows.

Duplicates / overlaps: pystray set + python/tk trays + win/ for Windows; kiko_tray_linux.c + gtk3 + qt6 + tqt3 for Linux.

Next steps:
1. Delete or archive `kiko_tray_linux.c`, `kiko_tray.py`, `pyproject.toml`, `installer.cfg`, `kiko_build_tray.py`.
2. Make BUILD.md, BUILD-MATRIX.md and gtk3/README agree on gtk3 status after one manual run of TEST-PLAN-MINT.md.
3. Decide for qt6 / mac / tqt3: build once and add CI, or mark experimental in README.
4. Close the gtk3 gaps above (Delete key, double-click first).

Audited: 2026-12-06, read-only; evidence = file:line / git log
