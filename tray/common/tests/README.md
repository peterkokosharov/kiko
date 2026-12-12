# tray/common/tests

11 C test programs for the core, no GUI: `test_json`, `test_http`, `test_mask`, `test_ini`, `test_util_icon`,
`test_edit`, `test_exchange`, `test_presenter`, `test_socket`, `test_model_dialog`, `test_providers`; helpers `kt_test.h` (assert macros),
`fake_view.h` (a fake `kt_view`). Registered in `tray/CMakeLists.txt` (one ctest each, timeout 60 s).

Build core only + run its 11 tests (no GUI toolkit needed; cJSON is vendored in `common/third_party/cjson`):
`cmake -S tray -B build/tray -DKT_BUILD_GUI=OFF -DKT_FETCH_CJSON=OFF && cmake --build build/tray && ctest --test-dir build/tray --output-on-failure`
(on Windows add `-C Release` to ctest). Green: `100% tests passed, 0 tests failed out of 11`. Red: `ctest` names the failing
test; run that one program directly (`build/tray/test_json` ...) to see the assertion; a failing `test_http`/`test_socket`
needs loopback networking. Not run by me (no C compiler on the checking machine).
