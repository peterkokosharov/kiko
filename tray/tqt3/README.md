# kiko TDE Panel Applet

**Status: experimental.** Never built or run by the author (no TQt3 here), no CI job. The supported trays are Windows
(`tray/win`) and GTK3 (`tray/gtk3`).

A TDE (Trinity Desktop Environment) kicker panel applet (TQt3) that controls the kiko-lite proxy server.
The Bulgarian original (Latin letters) is kept in `README.bg-latin.md`.

## Contents

| File | Description |
|------|-------------|
| `src/kiko_applet.cpp` | Main applet code (KPanelApplet) |
| `src/kiko_applet.h` | Applet header |
| `src/kiko_process.cpp` | Service control through `systemctl --user` (kiko-lite service) |
| `src/kiko_process.h` | Process header |
| `src/kiko_log_panel.cpp` | Log panel (billing/usage table) |
| `src/kiko_log_panel.h` | Log panel header |
| `kiko-applet.desktop` | Desktop entry for kicker |
| `icons/Kiko_*.png` | Icons for the different states |
| `CMakeLists.txt` | Build file |
| `compat_headers/` | TQt3 compatibility headers |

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
Not compiled yet (written without a TQt3/TDE toolchain). To check by eye: the pop-up list opens under the Roles
button, a click on the check box ticks it, a click outside closes it (in Qt3 a click on the item text does not tick).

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
