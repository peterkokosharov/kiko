# tray/common

The portable C core shared by all native trays (win, gtk3, qt6, mac, tqt3). Views implement `kt_view.h`.

| File | What |
|---|---|
| `kt_presenter.{c,h}` | State machine, menu, polling, dialogs wiring (largest file) |
| `kt_edit.{c,h}` | Edit models logic: dirty state, roles, save plan |
| `kt_model_form.*`, `kt_model_ops.*` | Add / Edit / Delete model form and API calls |
| `kt_backend_form.*`, `kt_backend_ops.*` | Providers screen (kiko backends): list, table cells, Add / from catalogue / Edit form with kiko's checks, Delete (in_use), Test, Start/Stop |
| `kt_exchange.*` | Export / Import / Doctor |
| `kt_http.*`, `kt_json.*`, `kt_util.*`, `kt_mask.*`, `kt_ini.*`, `kt_icon.*`, `kt_thread.*`, `kt_dialog.c`, `kt_view.h` | HTTP client, JSON helpers, strings, key masking, ini, icon drawing, threads, dialog models, view interface |
| `third_party/cjson/` | Vendored cJSON (see its README); do not edit |
| `tests/` | The 11 C tests (see `tests/README.md`) |

Build core only + run its 11 tests (no GUI toolkit needed; cJSON is vendored in `common/third_party/cjson`):
`cmake -S tray -B build/tray -DKT_BUILD_GUI=OFF -DKT_FETCH_CJSON=OFF && cmake --build build/tray && ctest --test-dir build/tray --output-on-failure`
(on Windows add `-C Release` to ctest). Green: `100% tests passed, 0 tests failed out of 11`. Red: `ctest` names the failing
test; run that one program directly (`build/tray/test_json` ...) to see the assertion; a failing `test_http`/`test_socket`
needs loopback networking. Not run by me (no C compiler on the checking machine).
