<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5, claude-opus-5-5 -->

# tray/tk - kiko tray, Tk 9 variant (stdlib only)

## What is here

- `__main__.py`, `app.py`, `client.py`, `model.py`: the `kiko_tk` package (window with one tab per kiko-lite
  panel, plus a real system-tray icon through the Tk 9 `tk systray` command).
- `edit.py`, `tests/test_edit.py`: the "Edit models" tab: roles as a drop-down field per model (`checkdrop.py`: the field is white and shows the ticked roles as text, primary first; the first click (or Tab) only gives it focus, and it turns yellow with a 2px border until focus is lost; the list opens on a second click while it has focus, or on Enter / Space / Down, with a check box per class; closes on click outside, a click on the field / Esc / Enter / focus loss; Up/Down move, Space toggles; the list scrolls when long; it opens inside the work area of the monitor the field is on, above the field when there is no room below; `KIKO_TK_NO_FOCUS=1` or `CheckDrop(grab_focus=False)` makes the list skip `focus_force`, used by the tests so they never take desktop focus; `tests/test_checkdrop.py`), Enabled as a check box per model, Save changes / Cancel. A poll rebuilds the tab only when the models changed, never while a roles list is open or an edit is unsaved. Nothing is written before Save; Save posts to `/kiko/v1/models/{name}/roles` and `/enabled` (enabling pings the model first and may be refused; the message shows in the tab). At least one role stays selected. `edit.py` is Tk-free and tested; `tests/test_app_edit.py` checks the tab in a real Tk window (skipped without one). The tab calls `/kiko/v1/*` with the management token (env `KIKO_API_TOKEN` or the token file of `kiko-tray.ini`), not the client key; one Save at a time, run off the Tk thread.
- `icons.py` (GENERATED, do not edit): the kiko icon of the native trays (`tray/win/kiko-tray.ico`) with an anti-aliased state badge dot (white ring, bottom-right: green ok, orange errors, red down, purple auth, grey unknown; colours from `model.COLORS`) as base64 PNG at 16, 24 and 32 px, plus an unbadged 32 px variant used as the window icon (`iconphoto`). `app.icon_size` picks 16/24/32 from the Tk scaling (DPI <= 108, <= 156, above). Regenerate with `python -I tools/build_tk_icons.py` (`--check` tells if it is stale); stdlib only (ICO parse, PNG decode/encode via zlib). `tests/test_icons.py`.
- `launcher.py`: staged by the installer as `kiko_tray_tk.pyw`; starts the tray hidden, logs start errors.
- `tests/test_model.py`: unit tests of the model logic (state, tooltip, table rows); no Tk needed.
- The Models tab ends its first columns with `context` and `max out` (`1M`, `262k`, `?` = unknown; `model.fmt_tokens`, a mirror of `kiko_lite.db.fmt_tokens`, data from `/ui/api/status`).
- Shared logic (health state, Start/Stop of the chain, token) is `tray/wincore/kiko_tray_core.py`.

## What it is for

Windows tray that needs no package: Python 3.14 with Tk 9 is enough. Icon badge colour follows `/health` on port 4000
(green ok, red down, grey waiting; amber when the panels list errors). Menu: Open window, Open web UI,
Start chain (runs `apps\kiko\kiko_chain.py` as a child), Stop chain (only that child; a chain started outside
the tray: "kiko was started outside the tray", nothing killed), Copy API token, Quit (also ends the child). Without Tk 9 (8.6)
there is no tray, only the window. Install: `python -I tools/win/install.py tray-tk`
(see `docs/WINDOWS-PORTABLE-INSTALL.md`, "Three tray variants and the swap test").

## What a human does

Install and uninstall with the commands above; start it from the Start menu entry "kiko tray (tk)". Run only
one kiko tray at a time. Port: 4000 by default, `kiko-tray.ini` or env `KIKO_PORT`; `--url` overrides all.
The panel tabs need a kiko-lite client key (`--key` or env `KIKO_TK_KEY`); without it the icon is still green
when `/health` answers, and the tooltip says the panels need a key.

## What an LLM does

Run `python -I -m unittest discover -s tray/tk/tests -t tray` from the repo root. Green: report OK. Red: check
`http://localhost:4000/health`; if kiko works, report "there is a problem" with the test output. Never fix.
