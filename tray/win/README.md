# tray/win - kiko tray for Windows (native C, Win32)

The reference tray: icon next to the clock, menu, Edit models / Add / Edit / Delete model, Providers (kiko backends), Export / Import / Doctor,
start and stop of a configured command. It is the Win32 *view* of the shared C core in `../common`.

**User guide:** [`docs/tray/windows.md`](../../docs/tray/windows.md) (screenshots included).
State: [`STATUS.md`](STATUS.md).

| File | What it is |
|---|---|
| `win_main.c` | `WinMain`: reads config (env, `kiko-tray.ini`, defaults), builds view and presenter, message loop |
| `win_view.c` | Tray icon, popup menu, text and table windows |
| `win_host.c` | Start / stop of the configured command (job object) |
| `win_edit.c`, `win_model.c`, `win_delete.c` | Edit models window, Add/Edit dialog, delete confirmation |
| `win_providers.c`, `win_provform.c` | Providers window (kiko backends) and its Add / Edit provider dialog |
| `win_exchange.c` | Export / Import / Doctor window |
| `win_dialogs.c`, `win_util.c`, `win_internal.h` | Dialog helpers, string/path helpers, private declarations |
| `kiko-tray.rc`, `.manifest`, `.ico` | Resources (icon, per-monitor DPI manifest) |

Build (Windows, Visual Studio Build Tools + CMake): `cmake -S tray -A x64 -B build/win` then
`cmake --build build/win --config Release`; CI does the same (`.github/workflows/win-tray.yml`). Test: the shared core
tests run with ctest (`ctest --test-dir build/win -C Release`); the Win32 view has no automated test.
Green: `kiko-tray.exe` is built and the core ctests pass. Red: read the first MSVC error; for a runtime problem check
the start command (`kiko-tray.ini` or `KIKO_TRAY_COMMAND`). Not verified by me: no compiler on the checking machine.
