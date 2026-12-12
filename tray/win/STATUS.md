# STATUS - tray/win

Purpose: native Windows view of kiko-tray (pure Win32): icon, menu, dialogs, Edit models, Add/Edit/Delete model,
Export/Import/Doctor, start/stop of a configured command. The reference implementation for the other ports.

State: done
Evidence:
- `git log -1 -- tray/win` = 2af3f30 2026-11-29 "MSVC build fix ... win_delete.c"; 9 .c files, about 3.9k lines
  (win_edit.c 1151, win_exchange.c 493, win_model.c 475, win_view.c 513).
- CI: `.github/workflows/win-tray.yml` builds it on every `tray/**` push and uploads the artifact win-kiko-tray.

What works:
- Providers window (`win_providers.c`, `win_provform.c`): live-tested 2026-12-12 against a separate kiko-lite on port 4012 (temp data dir, local stub provider): Add (manual and from the catalogue), Edit (changed fields only), Test (ok / failed), Delete incl. the in_use -> "disable its models" question, validation messages; PrintWindow screenshots in docs/tray/screenshots/windows/. Start/Stop not exercised (no supervisor in that kiko).
- Built here with w64devkit (MinGW) cmake; the MSVC build was not run.
- CI build (MSVC, `cmake -S tray -A x64`). Behaviour on a real desktop: BUILD-MATRIX says "build via CI, still
  unverified on a real desktop". I could not run it (no Windows compiler here) - not verified.
- Full feature list: matrix in `tray/STATUS.md`. Extras only here: search box, Delete key, double-click edit,
  per-monitor DPI manifest (`win/kiko-tray.manifest:21-22`), job object for the started process tree.

Missing / known gaps:
- Start needs `command` in kiko-tray.ini or KIKO_TRAY_COMMAND; there is no default (`win_main.c:10-11`).
- No autostart entry (no Run key code found).
- Credential Manager is only opened, never read (`win_view.c:407-411`).

Last checked: 2026-12-12 (README and user guide added; code not re-built here)

Docs accuracy: partly stale
- User guide: `docs/tray/windows.md` (11 screenshots, 2026-12-12; icon-area shot still missing); `README.md` added 2026-12-12.
- `docs/BUILD-MATRIX.md` Windows row does not mention Edit / Export; `docs/TEST-PLAN-WINDOWS.md` not checked.

Duplicates / overlaps: tray/tk and tray/python (Python Windows trays) do the same job; win/ is the only one that CI
builds as a tray product. (The old pystray set at the tray root was removed in 0.4.0.)

Next steps:
1. Walk TEST-PLAN-WINDOWS.md on a real desktop and record the result in BUILD-MATRIX.
2. Add an autostart option if wanted.

Audited: 2026-12-06, read-only; evidence = file:line / git log
