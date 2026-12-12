# docs/tray - user guides of the tray apps

One guide per tray app; screenshots in `screenshots/<app>/`. Folder state: [`STATUS.md`](STATUS.md).

| App | OS / desktop | Status | Guide |
|---|---|---|---|
| Windows tray, native C (`tray/win`) | Windows 10/11 | supported, reference | [`windows.md`](windows.md) (Bulgarian: [`windows.bg.md`](windows.bg.md)); screenshots in `screenshots/windows/` |
| GTK3 tray (`tray/gtk3`) | Linux Mint / Cinnamon, GTK3 desktops | supported | [`gtk3.html`](gtk3.html) (screenshots in `screenshots/gtk3/`); technical notes: [`gtk3-technical.md`](gtk3-technical.md) |
| TQt3 applet (`tray/tqt3`) | TDE / Trinity (Q4OS, Mint+Trinity) | experimental | [`tqt3.md`](tqt3.md) (screenshots in `screenshots/tqt3/`) |
| Tk tray (`tray/tk`) | Windows, Python/Tk | supported | uses the Windows guide |
| pystray tray (`tray/python`) | Windows, Python + Pillow | supported | uses the Windows guide |
| Qt6 tray (`tray/qt6`) | KDE Plasma | not maintained | no guide |
| macOS tray (`tray/mac`) | macOS | not maintained | no guide |

Nothing to build or test here. Green: every link in these files resolves (checked 2026-12-12).
Red: a moved file; fix the link, do not copy the file.
