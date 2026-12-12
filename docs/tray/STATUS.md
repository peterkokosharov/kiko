# STATUS - docs/tray

Purpose: all tray user guides in one place (decision 2026-12-12): `windows.md` (+ `windows.bg.md`), `gtk3.html`,
`gtk3-technical.md`, `tqt3.md`, screenshots in `screenshots/gtk3/` and `screenshots/tqt3/`.

State: partial
Last checked: 2026-12-12 (links of all files checked by script; images of gtk3 opened once: they are GTK3 screenshots)

Open items:
- `windows.md` has 11 screenshots (`screenshots/windows/`); still missing: tray icon area (Windows 11 overflow flyout needs a real click), Import / Doctor modes, Edit model, Delete confirmation.
- `windows.bg.md` is a Bulgarian copy of the former `docs/TRAY-USER-GUIDE.md`: same length (302 lines) before the
  2026-12-12 edit; it does NOT yet have the new section "Configuration (from the code)" of `windows.md`, and there is
  no Bulgarian copy of `gtk3.html` or `tqt3.md`. Not diffed line by line.
- `gtk3.html` is HTML while the others are Markdown (kept: it is the existing, styled guide).
- `gtk3-technical.md` (was `tray/gtk3/docs/GTK3-TRAY.md`) predates the Edit models / Add / Export windows (no text on them).
- No guides for qt6 and mac (experimental).
