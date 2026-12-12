# Kiko TQt3 tray guide

Note: the screenshots come from `tray/tqt3/tests/test_panels_app.cpp`, not from the live applet; the applet's Keys and Logs windows differ and have known bugs (see `tray/tqt3/docs/review-2026-12-12.md`).

This guide describes the TQt3 kicker applet (the "kiko Proxy" applet (`kiko_applet`)) and its panels/dialogs.

## Kicker applet

The applet runs inside the TDE kicker panel. Its icon reflects Kiko status:

- normal icon: Kiko is running and healthy;
- attention/error icon: Kiko is stopped, unreachable, or reports an error.

![Kicker panel with Kiko applet](screenshots/tqt3/kicker-panel.png)

Tray area (cropped):

![Kicker tray area](screenshots/tqt3/kicker-tray-area.png)

## Menu

Right-clicking the applet opens the menu:

- **Start / Stop / Restart / Kill** - controls the configured Kiko service.
- **Status** - opens the status dialog.
- **Show Logs** - opens the logs panel.
- **Edit models...** - opens the model editor panel.
- **Model classes** - opens the model classes table.
- **Keys** - opens the API key presence table.
- **Costs** - opens usage/cost totals.
- **Settings** - opens local tray settings.
- **Export / Import / Doctor** - placeholders (not fully implemented in TQt3 yet).
- **Configure...** - selects a config path.
- **About** - shows tray information.

![Kiko menu](screenshots/tqt3/kicker-menu-crop.png)

## Status panel

Shows the current Kiko state from the gateway:

- Kiko address;
- health result;
- version;
- uptime;
- database path;
- enabled model count;
- management API status.

Use it to confirm that the local gateway is running and reachable.

![Status](screenshots/tqt3/01_Status.png)

## Model classes panel

Shows the configured model classes as a read-only table:

- **Name** - class name (for example OPUS/SONNET/HAIKU);
- **Keyword** - routing keyword;
- **Role** - class purpose/description.

This panel is informational; classes are not edited here.

![Model classes](screenshots/tqt3/02_Model_classes.png)

## Keys panel

Shows API key presence for configured providers/backends.

- Lists key names and whether each key is present.
- Does not show key values.
- Useful for diagnosing missing credentials without exposing secrets.

![Keys](screenshots/tqt3/03_Keys.png)

## Costs panel

Shows usage and cost totals from Kiko:

- summary line: today cost, selected period cost, monthly cap;
- per-model table: model, USD, tokens in, tokens out.

Use it to see which models are consuming tokens/cost.

![Costs](screenshots/tqt3/04_Costs.png)

## Settings panel

Shows local tray/applet settings:

- Kiko address (`http://127.0.0.1:<port>`);
- poll interval;
- start command used by the tray;
- API token presence/source (token value is never shown).

This dialog is read-only. Settings are read from environment/config.

![Settings](screenshots/tqt3/05_Settings.png)

## About panel

Shows basic application information:

- tray name;
- short description;
- author;
- license.

![About](screenshots/tqt3/06_About.png)

## Edit models panel

The main editor for Kiko models. It works against the live gateway/database.

Available actions:

- **Enable/disable** a model.
- **Change roles** assigned to a model.
- **Set key reference** for a model.
- **Ping** one model or all models.
- **Save changes / Cancel / Refresh** for role/enabled edits.
- **New model...** - create a model (alias, upstream model id, backend, key name, context window, max output, roles, enabled, ping after save).
- **Edit model...** - edit the selected model.
- **Delete model** - delete the selected model.

Use this panel when adding or fixing model routing/configuration.

![Edit models](screenshots/tqt3/07_Edit_models.png)

## Logs panel

Shows recent billing/usage records from the local Kiko database.

Typical columns include timestamp, model, route, token counts, cost, latency, attempts, upstream model and error.

Use it to inspect recent requests and diagnose failing or expensive model calls.

![Logs](screenshots/tqt3/08_Logs.png)

## Notes

- Screenshots were captured with `tray/tqt3/tests/test_panels_app.cpp` (`--screenshots` mode) against a live local Kiko instance.
- Edit models and Logs use real local data (`~/.kiko/kiko.db` and the configured gateway).
