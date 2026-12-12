# STATUS - tray/common

Purpose: portable C core shared by all native trays: state machine and menu (kt_presenter), HTTP/JSON client,
Edit models logic, model form, Export/Import, dialog models, icon drawing, ini, threads. cJSON is vendored.

State: done (core); some parts used by two views only
Evidence:
- `git log -1 -- tray/common` = dd200f6 2026-11-30 "remove dead Codex menu item"; 12 .c files, 4.4k lines
  (kt_presenter.c 1616, kt_edit.c 816, kt_model_form.c 387).
- `tray/CMakeLists.txt:70-77` builds it as `kt_common`; ctest registers 10 tests (`CMakeLists.txt:176`).

What works:
- Presenter menu (`kt_presenter.c:98-111`): Start/Stop/Restart, Status, Logs, Models, Export / Import (only when the
  view offers `show_exchange`, :104), Model classes, Keys, Costs, Settings, About, Quit.
- Core tests run in Linux CI (`.github/workflows/tests.yml:45-70`). Windows CI builds only (`win-tray.yml:23-27`).
- I did not build or run anything: no compiler on the audit machine - not verified.

Missing / known gaps:
- Optional view hooks (`kt_view.h:164-178`): `show_exchange`, `exchange_done`, `model_done` are set only by win/ and
  gtk3/. qt6, mac and tqt3 get a menu without Export / Import and an Edit window without Add/Edit/Delete.
- (stale as of 2026-12-12) tqt3 now links kt_exchange, kt_model_form and kt_model_ops (`tqt3/CMakeLists.txt` `kt_core`).
- No autostart code anywhere in the core or the views (grep: only mac_host.m launchctl for start/stop).

Docs accuracy: partly stale
- `docs/GUI-LAYER.md:100` says the gtk3 edit window is "not compiled on a GTK machine yet"; BUILD-MATRIX says the
  Mint build works. `docs/GUI-LAYER.md:128` names `native/macos`, `native/qt` (real: tray/mac, tray/qt6).
- `third_party/cjson/README.md` matches CMake (vendored first, FetchContent v1.7.18 fallback).

Duplicates / overlaps: own HTTP/JSON next to `embedded/libkiko` (C) and `gateway/kikolib` (Python); same
contract, no golden check against kikolib.

Next steps:
1. Decide whether Exchange and the model form are required for every view; write it in GUI-LAYER.md.
2. Fix the stale lines in GUI-LAYER.md (paths, "not compiled").

Audited: 2026-12-06, read-only; evidence = file:line / git log

Open work (Providers review 2026-12-12):
- L5: `kt_bk_validate` accepts a name-shaped key VALUE (letters, digits, `_`) as a key reference, like the tk tray and kiko's own `key_name_problem`; kiko never echoes it. Optional: refuse known key prefixes (sk-, AIza, gsk_, nvapi-) in the form.
- L8: `kt_presenter.c` is over the 500-line rule (about 1800 lines; the Providers wiring is about 190 of them) and `tray/win/win_view.c` too. A split (for example `kt_presenter_prov.c` for the Providers section) is open work; the presenter struct would have to move to an internal header first.
