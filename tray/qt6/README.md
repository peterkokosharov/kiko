<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 (this README) -->

# tray/qt6 - KDE Plasma (Qt6) view of the kiko tray

User guide: none yet (experimental); the menus follow the Windows guide, [`docs/tray/windows.md`](../../docs/tray/windows.md). Index: [`docs/tray/README.md`](../../docs/tray/README.md).

**Status: experimental.** The code was written without a Qt6 desktop machine and has never been compiled or run; no CI job
builds it and it has no tests of its own. The supported trays are Windows (`tray/win`) and GTK3 (`tray/gtk3`).

It is a thin view on the shared C core in `tray/common/` (state machine, HTTP client, JSON, dialog models), like the
other ports. Missing against the Windows tray: Export / Import, Doctor, the Add / Edit / Delete model form, the
search box, autostart and copy-token. Build attempt (expect small compile errors, report them): `cmake -S tray -B build -DKT_GUI=qt`; see
[`docs/BUILD.md`](../../docs/BUILD.md) and [`docs/BUILD-MATRIX.md`](../../docs/BUILD-MATRIX.md).
