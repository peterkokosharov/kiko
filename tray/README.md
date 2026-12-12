# tray

Desktop tray front-ends for the kiko gateway. One portable C core (`common/`) plus one thin view per platform.
User guides: [`docs/tray/README.md`](../docs/tray/README.md). Folder state: [`STATUS.md`](STATUS.md).

| Folder | What | Status |
|---|---|---|
| `common/` (+ `tests/`) | Shared C core: state machine, HTTP/JSON client, Edit models, dialog models | supported |
| `win/` | Windows tray, Win32 (reference) | supported |
| `gtk3/` | Linux Mint / Cinnamon, GTK3 | supported |
| `tk/` | Windows tray, Tk 9, stdlib only | supported |
| `python/` | Windows tray, pystray + Pillow | supported |
| `wincore/` | Shared behaviour code of `tk` and `python` | supported |
| `qt6/`, `mac/` | KDE Plasma, macOS views | not maintained, never built |
| `tqt3/` | TDE / Trinity kicker applet (TQt3) | experimental |
| `tools/` | Build scripts per platform + gateway helpers (`kiko`, key/model setup); shipped in the .deb, so its notes are `tools.README.md` / `tools.STATUS.md` here | supported |
| `CMakeLists.txt` | Builds the core, the tests and the view of this platform (`-DKT_GUI=gtk|qt`) | |

Build core only + run its 10 tests (no GUI toolkit needed; cJSON is vendored in `common/third_party/cjson`):
`cmake -S tray -B build/tray -DKT_BUILD_GUI=OFF -DKT_FETCH_CJSON=OFF && cmake --build build/tray && ctest --test-dir build/tray --output-on-failure`
(on Windows add `-C Release` to ctest). Green: `100% tests passed, 0 tests failed out of 10`. Red: `ctest` names the failing
test; run that one program directly (`build/tray/test_json` ...) to see the assertion; a failing `test_http`/`test_socket`
needs loopback networking. Not run by me (no C compiler on the checking machine).
Python trays: `python tools/run_tests.py` from the repo root runs everything that can run on this machine (see `TESTING.md`).
