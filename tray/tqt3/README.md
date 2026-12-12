# kiko TDE Panel Applet

**Status: experimental, NOT READY to freeze.** Per its own commits (2026-12-11, `b813b54`..`8f4d64e`) and the
screenshots it was built and run on a TDE desktop once; there is no CI job and the toolchain versions were not
recorded. An independent review of 2026-12-12 found 6 HIGH defects (see [`docs/review-2026-12-12.md`](docs/review-2026-12-12.md)
and `STATUS.md`): **not ready to freeze**. It cannot be built on Windows. The supported trays are Windows (`tray/win`) and GTK3 (`tray/gtk3`).

**User guide (menu, every panel, screenshots):** [`docs/tray/tqt3.md`](../../docs/tray/tqt3.md).
Folder state: [`STATUS.md`](STATUS.md).

A TDE (Trinity Desktop Environment) kicker panel applet (TQt3) that controls the kiko-lite proxy server.
The Bulgarian original (Latin letters) is kept in `README.bg-latin.md`.

## Contents

| File / folder | Description |
|------|-------------|
| `src/` | Applet sources (see `src/README.md`): applet, service control, log panel, models panel, model dialog |
| `kiko-applet.desktop` | Desktop entry for kicker |
| `icons/` | State icons `Kiko_{idle,running,stopped,error}.png` (see `icons/README.md`) |
| `CMakeLists.txt` | Build file: `kt_core` (shared C core + cJSON) and the `kiko_applet.so` module |
| `compat_headers/` | `tq*` forwarding headers for TQt3 (see `compat_headers/README.md`) |
| `tests/` | Smoke tests and manual panel apps (see `tests/README.md`) |
| `README.bg-latin.md` | Older Bulgarian original (Latin letters); may lag behind |

The screenshots and the guide live in `docs/tray/` (`tqt3.md`, `screenshots/tqt3/`).

## The 11 fixes

1. `m_logPanel` initialised with `nullptr` (it was a garbage pointer, SIGSEGV on "Show Logs").
2. `m_logBuffer` added as a `TQStringList` (it was not declared).
3. Duplicate `#include "moc_kiko_log_panel.cpp"` removed (CMake generates the MOC source).
4. `TQTableItem` constructor: added the `TQTableItem::Never` EditType.
5. `setHorizontalHeaderLabels`, `setAlignment`, `setTextColor` do not exist in TQt3; replaced or removed.
6. `TQCheckBox`: added `#include <tqcheckbox.h>`.
7. `checkServiceStatus()` uses `m_serviceName` instead of the hard-coded `"kiko"`.
8. `.latin1()` on a temporary `TQString` fixed (dangling pointer).
9. `TDEGlobal::iconLoader()` / `TDEGlobal::dirs()`: null checks before use (SIGSEGV).
10. `m_iconStopped.pixmap()`: null check before `setPixmap`.
11. `setServiceName("kiko-lite")` matches `kiko-lite.service`.

## Edit models

The menu has "Edit models...": a window with one row per model - an Enabled check box and a Roles drop-down (the
button shows the selected roles, primary first; a click opens a list of all classes with a check box each, several
can be ticked; it closes on a click outside, Esc or Enter) - and the buttons Save changes / Cancel / Refresh. Nothing
is written before Save. The rules and the management-API calls are the shared C core in `../common` (`kt_edit.c`,
`kt_presenter.c`), built into the applet as `kt_core` (see CMakeLists.txt); `src/kiko_models_panel.*` only draws
the window. The management token comes from env `KIKO_API_TOKEN`, else the first line of `~/.kiko/api-token`.
Add / Edit / Delete of a model is a separate dialog (`src/kiko_model_dialog.*`, shared `kt_model_form` / `kt_model_ops`).
To check by eye: the pop-up list opens under the Roles button, a click on the check box ticks it, a click outside
closes it (in Qt3 a click on the item text does not tick).

## Tests

Separate CMake project in `tests/`. See `tests/README.md`. Short form (Mint/Q4OS with the packages above):

```bash
bash tray/tqt3/tests/bin/build-tests     # builds tray/tqt3/tests/build/
bash tray/tqt3/tests/bin/run-tests       # runs build/run_tests
```

**Known red:** per the review (H6) these tests do not compile or link in the current tree, so no result is claimed.
Intended green: `Total: 4, Passed: 4, Failed: 0` and exit code 0; `build/test_models_panel` 2/2. If the build fails, that is expected until H6 is fixed.

## Mint / Q4OS runbook (verify on a real TDE machine)

| Step | Command | Expected | If not |
|---|---|---|---|
| 1 Packages | `sudo apt install libtqt3-mt-dev tdelibs14-trinity-dev tdebase-trinity-dev tqt3-dev-tools libsqlite3-dev pkg-config libglib2.0-dev cmake build-essential` | exit 0 | Plain Linux Mint has no Trinity repo: add it first, or use Q4OS (Trinity ships there) |
| 2 Configure | `cd tray/tqt3 && cmake -S . -B build` | ends with `Build files have been written`; no FATAL_ERROR | `TQt development headers/libs not found` = step 1; `moc not found` = package `tqt3-dev-tools`; paths: `-DTDE_PREFIX=...` |
| 3 Build | `make -C build -j$(nproc)` | `build/kiko_applet.so` exists | Missing `ntq*.h`: check `compat_headers/`; missing `kpanelapplet.h`: `tdebase-trinity-dev` |
| 4 Tests | `bash tests/bin/build-tests && bash tests/bin/run-tests` | intended `Total: 4, Passed: 4, Failed: 0`; currently expected to FAIL to build (review H6) | `Tests not built` = run build-tests first; needs `DISPLAY` (TQApplication) |
| 5 Gateway | `curl -s http://127.0.0.1:4000/health` | JSON, HTTP 200 | Start kiko-lite: `systemctl --user start kiko-lite` |
| 6 Install | user-local steps under "Install" above, then `dcop kicker kicker restart` | applet "kiko Proxy" in Add Applet | Log out and in; check `~/.local/lib/trinity/kiko_applet.so` |
| 7 Look | compare the panels with `docs/tray/tqt3.md` | same menu and tables | Report the difference |

## Known gaps

- Export / Import / Doctor shows a text placeholder (`onExchange`).
- Service control (`kiko_process.cpp`) uses `systemctl --user` directly; the log panel reads SQLite directly.
- No CI job; not part of the 10 core ctests.
- Open defects: Keys always "present", Logs opens the wrong file, applet destruction stops the service, blocking calls: STATUS.md.

## Build

Requires (Debian/Q4OS/Trinity):
- `libtqt3-mt-dev` (TQt3 headers and libraries)
- `tdelibs14-trinity-dev` (TDE headers)
- `tdebase-trinity-dev` (kpanelapplet.h)
- `tqt3-dev-tools` (`tqmoc`)
- `libsqlite3-dev`
- `pkg-config`, `libglib2.0-dev`, `cmake`, `build-essential`

```bash
cd tray/tqt3
rm -rf build
cmake -S . -B build
make -C build -j$(nproc)
```

Result: `build/kiko_applet.so`.

## Install

Kicker may load the applet from a user-local path or from the system path (depending on setup).
Install to both locations when in doubt.

System-wide (needs sudo):

```bash
sudo cp build/kiko_applet.so /opt/trinity/lib/trinity/
sudo cp kiko-applet.desktop /opt/trinity/share/apps/kicker/applets/
sudo cp icons/Kiko_*.png /opt/trinity/share/icons/hicolor/22x22/apps/
```

User-local (no sudo):

```bash
mkdir -p ~/.local/lib/trinity ~/.local/share/icons/hicolor/22x22/apps
cp build/kiko_applet.so ~/.local/lib/trinity/
cp icons/Kiko_*.png ~/.local/share/icons/hicolor/22x22/apps/
```

After copying files, restart kicker and add the applet:

```bash
# as the desktop user (not root)
dcop kicker kicker restart
# or: /opt/trinity/bin/dcop kicker kicker restart
```

If `dcop` is not available in the current shell, log out/log in from the TDE session.
Then right-click the panel → Add Applet → "kiko Proxy".

## Uninstall

Remove the applet files from both locations:

```bash
# system-wide
sudo rm -f /opt/trinity/lib/trinity/kiko_applet.so
sudo rm -f /opt/trinity/lib/trinity/kiko_applet.la
sudo rm -f /opt/trinity/share/apps/kicker/applets/kiko-applet.desktop
sudo rm -f /opt/trinity/share/icons/hicolor/22x22/apps/Kiko_*.png

# user-local
rm -f ~/.local/lib/trinity/kiko_applet.so
rm -f ~/.local/lib/trinity/kiko_applet.la
rm -f ~/.local/share/icons/hicolor/22x22/apps/Kiko_*.png
```

Then restart kicker and remove the applet from the panel if it is still listed.

## Run

The applet manages `kiko-lite.service` (systemd user unit):

```bash
systemctl --user status kiko-lite.service
systemctl --user restart kiko-lite.service
```

## Port

The kiko-lite proxy listens by default on `http://127.0.0.1:4000`. Health endpoint: `GET /health`.

## Author

Peter Kokosharov <peter.kokosharov@gmail.com>

License: MIT, Peter Kokosharov <peter.kokosharov@gmail.com>
