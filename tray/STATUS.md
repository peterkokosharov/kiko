# STATUS - tray (root)

Purpose: desktop tray front-ends for the kiko gateway. One native C core (`common/`) plus one thin view per
platform (`win`, `gtk3` supported; `qt6`, `mac`, `tqt3` experimental), and separate Python trays (`python`, `tk`,
`wincore`; own STATUS files).

State: partial (Windows is the reference; gtk3 follows; qt6, mac and tqt3 are experimental, never built)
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
| Add model / Edit model form (name + backend list, key NAME check) | yes | yes | no | no | yes (not ready, see tqt3/STATUS.md) |
| Delete model (last-of-role confirm) | yes | yes | no | no | yes (not ready) |
| Providers screen (kiko backends: list, Add / from catalogue, Edit, Test, Delete + disable models, Start/Stop) | yes (win_providers.c, win_provform.c; live-tested 2026-12-12) | core ready, no view yet | no | no | core ready, no view yet |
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
| Tests | ctest core | ctest core | none | none | own, do not build (review 2026-12-12 H6) |
(* never compiled; "not compiled yet" in the last commits 3fb9ad9, 4c579f5, 7f7dd0b.)

Exact gtk3 gaps against win/ (ported 2026-12-05, 56ee529):
1. No Delete key, no double-click to edit (win_edit.c:803, :1136; gtk needs a name click, gtk_edit.c:302-306).
2. No start-command setting or ini; env KIKO_UNIT only; port/token from env (`gtk3/README.md`, Configuration).
3. No per-monitor DPI handling; only 200% looked at.
4. Key store is "open seahorse" only; the model dialog cannot add a key.
5. No automated test of the GTK layer; docs disagree whether it ran (README untested vs BUILD.md "verified 6/6").
6. docs/tray/gtk3-technical.md (was gtk3/docs/GTK3-TRAY.md) has nothing on the three new windows.

Old root files: `kiko_tray_linux.c`, `kiko_tray.py`, `pyproject.toml`, `installer.cfg`, `kiko_build_tray.py` and the old
pystray tray in `python/` were removed in 0.4.0 (commit 6ed4164). `python/` keeps only `winapp.py` + `launcher.py`.

What works:
- Windows CI build and Linux CI build + core ctest are green by design (not re-run here: no cmake or compiler).

Missing / known gaps:
- qt6, mac never built; tqt3 built once on 2026-12-11 but not ready to freeze (review `tqt3/docs/review-2026-12-12.md`: 6 HIGH); no Export/Import in qt6/mac/tqt3, model form only in tqt3; no CI.
- No autostart and no copy-token in any native port.
- tqt3 has its own service control and reads SQLite directly (second code path).

Docs accuracy: accurate after the 0.4.0 pass
- Root README tray table lists every folder once, with its status; qt6, mac and tqt3 READMEs say "experimental".
- `docs/BUILD.md`, `BUILD-MATRIX.md`, `GUI-LAYER.md` and `gtk3/README.md` agree on the gtk3 status.
- `docs/BUILD.md:4` "6/6 tests" is not repeated any more; CMake registers 10 tests (`CMakeLists.txt:176`).
- `docs/gateway/Q4OS-TRAY-PLAN.md` is a plan for the experimental TQt3 applet (historical parts marked).

Duplicates / overlaps: python/tk trays + win/ for Windows; gtk3 + qt6 + tqt3 for Linux.

Next steps:
1. One manual run of `docs/TEST-PLAN-MINT.md` for the gtk3 Edit models / Export windows.
2. Decide for qt6 / mac / tqt3: build once and add CI, or keep them experimental.
3. Close the gtk3 gaps above (Delete key, double-click first).

Last checked: 2026-12-12 (docs only). Mismatch: tqt3 is no longer "never built" - its own commits of 2026-12-11 say built and run on TDE; `common` omits-claim for kt_exchange is stale (tqt3 CMake links it). User guides moved to `docs/tray/` (index there).

Audited: 2026-12-06 (refreshed after the 0.4.0 clean-up); evidence = file:line / git log
