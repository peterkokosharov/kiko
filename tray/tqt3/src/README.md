# tray/tqt3/src

Sources of the kiko TDE kicker applet. Built by `../CMakeLists.txt` into `kiko_applet.so`; see `../README.md`.

| File | What it is |
|---|---|
| `kiko_applet.{h,cpp}` | The applet (KPanelApplet): icon, right-click menu, Status / Classes / Keys / Costs / Settings / About dialogs |
| `kiko_process.{h,cpp}` | Start / stop / restart / kill and state of `kiko-lite.service` via `systemctl --user` |
| `kiko_log_panel.{h,cpp}` | Logs window: reads SQLite directly; the applet passes the YAML config path instead of the DB path (review H2, open) |
| `kiko_models_panel.{h,cpp}` | "Edit models" window; drawing only, rules and API calls are in `../../common` (`kt_edit`, `kt_presenter`) |
| `kiko_model_dialog.{h,cpp}` | Add / Edit model dialog (`kt_model_form`, `kt_model_ops`); Delete is in the models panel |

Build: only through the parent project (needs TQt3/TDE; Linux). Test: `../tests/` (see its README). Green = the
parent build produces `build/kiko_applet.so`. Red: read the first compiler error; missing headers mean a missing
package or `../compat_headers`. Do not edit headers in `../compat_headers` by hand.
