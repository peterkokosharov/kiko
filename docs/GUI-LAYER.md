# GUI layering of kiko-tray (native C/C++)

Like Mozilla: one portable core, one thin GUI layer per OS. Status: **written, never compiled** (the
authoring machine has no C compiler; see BUILD.md and the test plans for how to verify).

```
native/
  common/    portable C11, no GUI: state model, menu model, presenter, HTTP client, JSON (cJSON wrapper),
             key masking, worker thread, icon renderer, dialog model, the kt_view interface
  win32/     Windows: Win32 API only (hidden window, Shell_NotifyIconW, native dialogs)
  gtk/       Linux Mint / Cinnamon: GTK3 + XAppStatusIcon (GtkStatusIcon fallback)
  qt/        KDE Plasma (also usable elsewhere): C++17, Qt6 or Qt5 Widgets, QSystemTrayIcon
  macos/     macOS: Objective-C (ARC), NSStatusItem, NSMenu, NSWindow
  tests/     CTest, pure C tests of common/ (fake view, fake HTTP, loopback socket)
  third_party/cjson/   cJSON 1.7.18 (vendored or fetched by CMake)
```

## What is common and what is per-OS

| Common (`native/common`) | Per OS (`native/<layer>`) |
|---|---|
| polling kiko `/health`, state machine (starting/ok/degraded/down) | the tray icon (draw/show/update) |
| menu content and enabled flags | rendering the menu, popup, click handling |
| dialog **content** (`kt_dialog`: summary, table or text, buttons) | native dialog windows |
| all HTTP+JSON to `127.0.0.1` (API-CONTRACT.md) | start/stop of kiko (`kt_host.service`) |
| key masking (`NAME: *****`), log redaction | opening the OS key store |
| state icon pixels (`kt_icon_render`) | turning pixels into an OS icon |
| worker threads | the event loop and `post_to_ui` |

## The interface (`common/kt_view.h`)

A GUI layer fills a `kt_view` (struct of function pointers) and gets a `kt_events` from `bind`:

```
kt_view:   bind, claim_single_instance, set_state(state, tooltip), set_menu(items, n),
           show_dialog(kt_dialog*), notify(text), open_key_store(), post_to_ui(fn, arg),
           run(), quit()            + key_store_label (text of the wallet button, or NULL)
kt_events: on_menu_item(id), on_default_action() [icon double-click -> Status],
           on_dialog_button(kind, button_id), on_dialog_closed(kind)
kt_host:   service(action start|stop|restart, msg)      (blocking, runs on a worker)
```

Strings are UTF-8. Pointers passed to a view function are valid only during the call; the view copies
what it keeps.

## THREADING RULE (the one rule that matters)

1. **Every `kt_view` function and every `kt_events` callback runs on the UI thread**, except `post_to_ui`
   and `quit`, which may be called from any thread.
2. **The UI thread never blocks**: no HTTP, no process control, no file reads. The presenter does that on
   its worker thread (one job queue) and a poll thread, and hands every result back through
   `post_to_ui(fn, arg)`.
3. Presenter state is touched only on the UI thread; workers use immutable configuration.
4. `kt_presenter_free` is called after `run()` returned; views must stop calling events during their own
   destroy (they set their events pointer to NULL first).

`post_to_ui` per layer: Win32 `PostMessage` to the hidden window + queue; GTK `g_idle_add`; Qt
`QMetaObject::invokeMethod(qApp, ..., Qt::QueuedConnection)`; macOS `dispatch_async(main queue)`.

## The "Edit models" window (optional `kt_view.show_models_edit`)

All rules live in the common core, not in a toolkit: `common/kt_edit.c` (dirty state, role rules, save plan, put-back
after a partial failure; unit tests `common/tests/test_edit.c`) and the presenter (`kt_presenter.c`: loads
`GET /kiko/v1/models` + `/classes`, merges a poll into the open window without touching unsaved edits (the part of an edited row
the user did not touch, roles or enabled, follows the server, so a save never writes back a stale value),
saves through `POST /kiko/v1/models/{name}/roles` and `/enabled` with the management token, one save at a time, a
60 s timeout for an enable because the server pings the model first; tests in `test_presenter.c`).
A view only renders the `kt_edit_*` getters and sends the clicks through `kt_events`
(`on_edit_enabled(row, on)`, `on_edit_role(row, class, on)`, `on_edit_save`, `on_edit_cancel`, `on_edit_closed`);
after each event the presenter calls `show_models_edit(edit, focus)` again, so a refused untick puts the check box
back. `focus` is 1 only for a menu click; polls, edits and saves must never steal the focus. A view that leaves
`show_models_edit` NULL keeps the read-only Models table.

Behaviour (the same as the tk tray): per model row an Enabled check box and a Roles drop-down - a compact field with the
selected roles as text, primary first ("OPUS, EYES"); a click opens a list of ALL classes with a check box each; several
can be ticked, the list stays open, and closes on a click outside, Esc or Enter. At least one role stays (the last
untick is refused with a status-line message); the primary stays while it is selected, else the first remaining stored
role. Save changes / Cancel buttons, a status line ("2 models changed", the refusal, "Failed: model enabled: reason"),
`*` after the name of a row with unsaved edits.

Key and Ping (shared logic in `kt_edit.c` / `kt_presenter.c`, tests in `test_edit.c` and `test_presenter.c`): every row
carries `key_ref`, `key_present`, `key_hint` and `last_ping_*` from `GET /kiko/v1/models` (never a key value).
`kt_edit_key_text` is the reference or "no key set", `kt_edit_key_state` present / missing / none, `kt_edit_last_check`
"12:00", "2026-11-27 12:00", "never" or "pinging...", `kt_edit_status_reason` why the status is what it is ("not
checked yet - press Ping", "last check 12:00 failed: <error>", "last check 12:00 ok, 340 ms").
`on_edit_ping(row)` (row -1 = every row not pinging yet) runs `POST /kiko/v1/models/{name}/ping` on a separate ping
worker, one after the other, so loads and saves never wait for a ping; the reply updates the row at once and a reload
follows. `on_edit_key_ref(row, text)` checks the text like the server (`[env:|keystore:|dotenv:]NAME`; a pasted value is
refused without being echoed) and sends `POST /kiko/v1/models/{name}/key_ref`.

Export / Import (optional `kt_view.show_exchange` + `exchange_done`; logic and texts in `common/kt_exchange.c`, tests in
`test_exchange.c`): the menu item "Export / Import..." appears only when the view has both. `on_exchange(req)` runs
export (`GET /kiko/v1/export?format=`), dry run / apply (`POST /kiko/v1/import?format=&dry_run=1|0[&allow_retarget=1]
[&prune=1]`, a 400 refusal carries the same report) or doctor (`GET /kiko/v1/doctor`) on the worker; the view writes
and reads the files itself (the core never touches the file system).

| Layer | Rendering | Notes |
|---|---|---|
| Win32 `win/win_edit.c`, `win/win_exchange.c` | report ListView with `LVS_EX_CHECKBOXES` (the box = Enabled); Roles and Key are plain text cells: the first click (or Enter) focuses one (yellow, 2px border), a second click / Enter / F2 opens ONE editor - the roles popup (ticks are committed by Enter or a click outside, Esc drops them) or an edit field for the key reference; a drawn key glyph (green present, red missing, grey none), Last check, a drawn Ping button per row and "Ping all"; the status reason is the row tooltip and the line under the table; Export / Import window with the standard file dialogs | built on Windows; the new cell focus / editors / Ping / Export-Import UI not yet clicked through by hand (test plan rows 24-26) |
| GTK3 `gtk3/gtk_edit.c` | GtkGrid, GtkCheckButton, GtkMenuButton + modal GtkPopover with GtkCheckButtons | built in CI (job `gtk3-tray`); the Edit models window has not been walked through by hand on Mint |
| Qt6 `qt6/qt_edit.cpp` | QTableWidget, QToolButton + QMenu holding one QWidgetAction with QCheckBoxes (menu stays open) | not compiled yet; no Q_OBJECT |
| TQt3 `tqt3/src/kiko_models_panel.*` | TQGrid of TQCheckBox / TQPushButton, pop-up TQListView with TQCheckListItems; menu item "Edit models..." in the applet; the applet links the C core (`kt_core` in its CMake) and runs the presenter | not compiled yet |
| macOS `mac/mac_edit.m` | NSGridView, NSButton check boxes, transient NSPopover with check boxes | not compiled yet |

## Adding a new GUI layer (checklist)

1. Create `native/<name>/` with a `*_main` (reads config: `KIKO_PORT`, `KIKO_API_TOKEN` or
   `~/.kiko/api-token`; fills `kt_config`), a `*_view` (implements `kt_view`) and a `*_host`
   (implements `kt_host.service` for that OS).
2. Implement all `kt_view` functions; call `kt_events` as described; copy anything you keep.
3. Draw state icons with `kt_icon_render(size, state, bgra?, buffer)` (straight alpha); no icon files.
4. Dialogs: render `kt_dialog` (summary label; table if `ncols > 0` else read-only text; footer; buttons +
   your own Close). One window per `kind`; showing an open kind updates and re-focuses it.
5. Single instance (`claim_single_instance`), quit that removes the icon, `post_to_ui` that is thread safe.
6. Add a branch to `native/CMakeLists.txt`; document the build and a test plan in `docs/`.

## Adding the TQt layer (Q4OS / Trinity, C++)

The core is C with `extern "C"` guards in `kt_view.h`/`kt_presenter.h`; wrap the other includes in
`extern "C" { }` (see `native/qt/qt_internal.h`). TQt (Qt3-based) differs from Qt5/6 in API names but not
in the shape of the work: `TQSystemTray` (XEmbed tray) for the icon, `TQPopupMenu` for the menu,
`TQDialog` + `TQTable` + `TQTextEdit` for dialogs, a `TQCustomEvent` posted with `tqApp->postEvent` for
`post_to_ui`. Copy `native/qt/` as the starting point, keep `kt_host.service` as `systemctl --user` (or
the init system of the target), and add a `KT_GUI=tqt` branch to CMake.

## macOS and Qt layers

`native/macos` and `native/qt` are skeletons "as complete as possible without a compiler". They follow
the same interface; their test plans are `TEST-PLAN-MACOS.md` and `TEST-PLAN-PLASMA.md`. macOS notes:
coloured status icon (not a template image), `LSUIElement` agent app (no Dock icon), notifications through
AppleScript `display notification`, start/stop through `launchctl` for `docs/macos/com.kiko.lite.plist`.
Qt notes: no `Q_OBJECT` classes (no moc step), KDE Wallet manager looked up as
`kwalletmanager6` / `kwalletmanager5` / `kwalletmanager`.
