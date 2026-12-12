<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5, claude-opus-5-5 -->
# kiko tray - a very simple guide (Windows)

This guide is for the small kiko icon near the clock on Windows. You do not need to know programming.

Every step says what to do. The line "You will see" says what should happen.

Words you will meet:

- **model** - one AI helper that kiko can talk to.
- **role** - a job label for a model, such as OPUS, SONNET, HAIKU, CODER or EYES.
- **key** - a secret password that a provider gave you. kiko keeps it safe in Windows. You never type it into the tray.
- **ping** - a tiny test question sent to a model to see if it answers.

## What the tray can do today, and what is coming soon

| You want to | Tray today |
| --- | --- |
| Turn a model on or off | Yes (Edit models window) |
| Change the roles of a model | Yes |
| Change which key a model uses | Yes (you change the key NAME, not the key) |
| Test one model or all models | Yes (Ping, Ping all) |
| Export or import the whole model list | Yes (Export / Import) |
| Read the logs | Yes (Logs) |
| Change name, upstream id, backend, key NAME, context, max out | Yes (Edit... in the Edit models window, see "Edit a model") |
| Add a new model | Yes (Add model..., see "Add a model") |
| Delete a model | Yes (Delete..., see "Delete or disable a model") |
| Add, change, test or delete a provider (kiko backend) | Yes (Providers..., see "Providers") |
| Find a model in a long list | Yes (the Search box above the table) |
| Type a key into the tray | Coming soon. Use the Windows Credential Manager (see "Keys"). |
| Change settings (port, start command) | Coming soon. The Settings window only shows them. |

## 1. Open the tray

1. Find the kiko icon near the clock, at the bottom right of the screen. If you cannot see it, click the small arrow "^" next to the clock.
   You will see: a small row of icons, with the kiko icon among them.
2. Right-click the kiko icon.
   You will see: a menu with these lines: Start kiko, Stop kiko, Restart kiko, Status, Logs, Models, Export / Import..., Model classes, Keys, Costs, Settings, About, Quit.
3. If kiko is not running, click **Start kiko**.
   You will see: a short message "kiko started". The icon changes after a moment.
4. Click **Status** to check that kiko is alive.
   You will see: a small window with the address, version and number of enabled models.

Notes:

- If you start the tray twice you will see "kiko-tray is already running (look for its icon near the clock)". That is fine.
- **Stop kiko** only works for a kiko that the tray started itself. If kiko was started another way, the tray says so and stops nothing.
- **Settings** only shows information. You cannot change anything there yet.

## 2. The Edit models window

1. Right-click the kiko icon.
2. Click **Models**.
   You will see: a window called "kiko - Edit models" with a Search box at the top, a table with one row per model, and these buttons at the bottom: Save changes, Cancel, Refresh, Ping all on the left, and Add model..., Edit..., Delete... on the right.

What each column means:

- **Enabled** - a tick box. Ticked means kiko may use this model. Not ticked means kiko ignores it.
- **Name** - the short name of the model (its alias). A star `*` after the name means you changed this row and did not save yet.
- **Roles** - the job labels of the model. The first one is the main (primary) role.
- **Key** - a small key icon and the key NAME. Green icon: the key was found. Red icon: the key is missing. Grey icon: no key is set for this model.
- **Status** - what kiko knows about the model: ok, error, unknown, or "not checked" (nobody tested it yet).
- **Last check** - the time of the last ping, and the word "failed" if it failed.
- **Ping** - a button on the row. It tests that one model.
- **Context** - how much text the model can read at once, for example 1M or 128k. A "?" means not known.
- **Max out** - the longest answer the model can give, for example 64k. A "?" means not known.

Good to know:

- Nothing is saved until you click **Save changes**. **Cancel** closes the window and keeps everything as it was.
- Hover the mouse over a row to see the full reason for its status. The same text is also shown in the line under the table when you select the row.
- **Refresh** reads the list again from kiko.
- To change Name, upstream id, backend, Context or Max out, use **Edit...** (see "Edit a model").

Find a model with the Search box:

1. Click into the **Search** box above the table and type a part of a name, an upstream id, a backend or a role, for example `nvidia` or `coder`.
   You will see: only the rows that contain your text. Next to the box: "2 of 12 shown".
2. Delete the text in the box to see all models again.
   You will see: every model, and "12 models" next to the box.

## 3. Ping one model, or ping all

Ping one:

1. Find the model in the table.
2. Click the **Ping** button on its row.
   You will see: the row shows "pinging..." (this can take up to 40 seconds).
3. Wait.
   You will see: Status and Last check update. A good answer shows "ok" and the time. A bad answer shows "failed" in Last check.

Ping all:

1. Click **Ping all** at the bottom.
   You will see: every row shows "pinging..." one after another.
2. Wait until all rows have an answer.
   You will see: a time in Last check for each row.

Note: a ping sends one very small question to the real provider. Free models may refuse it when you ask too often.

## 4. Change roles

1. In the Edit models window, click once on the **Roles** cell of the model.
   You will see: the cell turns yellow with a thick border.
2. Click the same cell again (or press Enter).
   You will see: a small list opens with one tick box per role. The main role says "(primary)".
3. Tick or untick the roles you want.
   You will see: the ticks change. A model must always keep at least one role. If you untick the last one you will see the message "<name> keeps at least one role".
4. Press Enter, or click anywhere outside the list.
   You will see: the list closes and the row gets a `*` after its name.
5. Click **Save changes**.
   You will see: a short line saying how many models were changed.

To cancel a role change before it is saved, press Esc while the list is open.

## 5. Add a model

1. Open **Models** from the tray menu.
   You will see: the Edit models window.
2. Click **Add model...** (bottom right).
   You will see: a window "kiko - Add model". The Edit models window behind it is grey until you close this one.
   If you see "First save or cancel the changes in the table", click **Save changes** or **Cancel** first.
3. Fill in the boxes:
   - **Name** - the short name you will use for the model, for example `groq-llama`. Letters, digits and `. _ : -`, no spaces.
   - **Upstream model id** - the provider's own name for the model, for example `llama-3.3-70b-versatile`. No spaces.
   - **Backend** - choose where the model lives from the list (for example `nvidia (FREE)`). The word in brackets is the profile.
   - **Key NAME** - the NAME of the key, for example `NVIDIA_API_KEY`. Never the key itself. Leave it empty to use the backend's own key.
   - **Context** and **Max out** - numbers of tokens, for example `128000` or `128k`, `1M`. Leave them empty if you do not know them.
   - **Roles** - tick one or more roles. At least one must stay ticked.
   - **Enabled** - leave it ticked to switch the model on. kiko first sends a test question; if there is no answer, the model is saved but stays off.
   - **Ping after save** - tests the model once after saving (used when Enabled is not ticked).
4. Look at the line under the Key NAME box.
   You will see: "Key found in the Windows Credential Manager." in green, or a red line that says the key is missing and the exact name to store it under. Then add the key (see "Keys") and come back; the dialog does not need it to save.
5. Click **Save**.
   You will see: "Saving..." (switching on can take up to 40 seconds). Then the window closes, the new row is in the table, and the line at the top says, for example, "groq-llama added and switched on (it answered the test)."
   If something is wrong, the window stays open and a red line says what to fix, for example "Please choose a backend." The cursor jumps to that box.

To stop without saving, click **Cancel** or press Esc.

Another way, for many models at once: Export, edit the file, Import with a check first (see "Export / Import"). The web console (`http://127.0.0.1:4001`, page Models) can add models too.

## 6. Edit a model

Change the whole record in the tray:

1. Open **Models** from the tray menu.
2. Double-click the **Name** of the model (or click its row once and then **Edit...**).
   You will see: a window "kiko - Edit model", filled in with the model's values. The main role says "(primary)".
3. Change what you need: Name, Upstream model id, Backend, Key NAME, Context, Max out, Roles, Enabled.
   - Empty Context or Max out means "not known".
   - If you change the Backend or the Upstream model id, kiko switches the model off and, with Enabled ticked, switches it on again only after a test answer.
4. Click **Save**.
   You will see: the window closes and the line at the top says, for example, "nemo saved." Only the boxes you changed are sent to kiko.

Quick changes without the dialog, right in the table:

- Enabled: the tick box of the row (then **Save changes**).
- Roles: see "Change roles".
- Key NAME:
  1. Click the **Key** cell of the model once.
     You will see: the cell turns yellow.
  2. Click it again (or press Enter).
     You will see: a small text box over the cell and, in the line under the table, "Key reference: ...".
  3. Type the NAME of the key, for example `NVIDIA_API_KEY`. Never type the key itself.
  4. Press Enter.
     You will see: the key icon turns green if kiko finds a key with that NAME, or red if it does not. Press Esc instead to cancel.

Thinking, price and timeout are not in the tray dialog; use the web console (`http://127.0.0.1:4001`, page Models, **Edit**) for those.

## 7. Delete or disable a model

Disable (safe, easy to undo), in the tray:

1. Open **Models** from the tray menu.
2. Remove the tick in the **Enabled** column of the model.
   You will see: a `*` after the name.
3. Click **Save changes**.
   You will see: the model is now off.

To switch it on again, tick the box and click **Save changes**. kiko first pings the model. If the ping fails, the model stays off and you see the reason.

Delete (cannot be undone), in the tray:

1. Open **Models** from the tray menu.
2. Click the row of the model once, then click **Delete...** (or press the Del key).
   You will see: a question "Delete the model "<name>"? This cannot be undone."
3. Click **Yes** (or **No** to keep it).
   You will see: the row is gone and the line at the top says "<name> deleted."
4. If this model is the last switched-on model with one of its roles, kiko asks once more:
   You will see: "<name> is the last enabled model with the role OPUS: after the delete, requests for OPUS find no model. ... Delete it anyway?"
   Click **No** to keep it (then perhaps add another model with that role first), or **Yes** to delete it anyway.

When in doubt, disable instead of delete.

## 8. Keys

A key is the secret that lets kiko use a provider. Rules:

- The tray never shows a key and never needs one. It only knows the key NAME, for example `NVIDIA_API_KEY`.
- The key itself lives in the Windows Credential Manager. Windows protects it.
- Never write a key in an e-mail, a chat or a file.

Where the key lives: kiko looks for a generic credential whose name is `KIKO/<PROFILE>/NAME`. Today the standard profile is `KIKO_IDENTITY`, so a key called `NVIDIA_API_KEY` is stored as `KIKO/KIKO_IDENTITY/NVIDIA_API_KEY`. The newer profile form `KIKO/<PROFILE>/NAME` (profile WORK, PERSONAL or FREE) is understood by the kiko server. The tray key box does not accept that form yet. Ask the person who set up kiko which profile you use.

See which keys are known:

1. Right-click the tray icon and click **Keys**.
   You will see: a table with Key and Status. A key value is never shown, only a masked name.
2. To open the Windows page for keys, click the button **Open Credential Manager**.
   You will see: the Windows "Credential Manager" window.

The Add / Edit model window shows under the Key NAME box whether a key is stored under that NAME, and its **Open Credential Manager** button opens the same Windows page.

Add a key with the Windows Credential Manager (storing a key in the tray itself is coming soon):

1. Open the Windows Credential Manager (the button above, or press the Windows key, type "Credential Manager" and press Enter).
   You will see: a window with "Web Credentials" and "Windows Credentials".
2. Click **Windows Credentials**.
   You will see: a list of saved items.
3. Click **Add a generic credential**.
   You will see: a small form with three boxes.
4. In **Internet or network address**, type the target name, for example `KIKO/KIKO_IDENTITY/NVIDIA_API_KEY`. Use capital letters exactly as the model's key NAME is written.
   You will see: your text in the box.
5. In **User name**, type `kiko`.
   You will see: `kiko` in the box.
6. In **Password**, paste the key that the provider gave you. Copy it from the provider's page. Do not send it to anyone.
   You will see: dots instead of letters.
7. Click **OK**.
   You will see: a new line `KIKO/KIKO_IDENTITY/NVIDIA_API_KEY` in the list.
8. Go back to the tray, open **Models** and click **Refresh**.
   You will see: the key icon of that model turns green. Click **Ping** to be sure.

If the icon stays red, the target name does not match. Check the capital letters, the slashes and that the model's Key cell holds the same NAME.

## 9. Export / Import

Use this to back up the model list, to copy it to another computer, or to edit many models in a text file.

Export (no key is ever written to the file):

1. Right-click the tray icon and click **Export / Import...**.
   You will see: a window "kiko - Export / Import".
2. Choose **Export**.
   You will see: the button below changes to **Export and save as...**.
3. In **File format**, pick one. XML is the normal choice. YAML is easier to read.
4. Click **Export and save as...**.
   You will see: the standard Windows "Save" window.
5. Choose a folder and a file name, then click Save.
   You will see: a line "<number> bytes written to <path>".

Import, with a safe check first:

1. In the same window choose **Import**.
   You will see: the button changes to **Pick file and preview...**.
2. Pick the same **File format** as the file.
3. Click **Pick file and preview...**, choose the file and open it.
   You will see: "checking the file (dry run, nothing is written)...". Then a list of what would be added, changed, left alone or removed. Nothing is changed yet.
4. Read the list. If it shows an error, fix the file and start again.
   You will see: the **Apply** button stays grey while there is an error.
5. If the list is what you want, click **Apply**.
   You will see: "applying..." and then the result. New models start switched off. Switch them on in the Edit models window, which pings them first.

Two tick boxes, leave them empty unless you are sure:

- "re-point existing models (allow_retarget; they are changed and left disabled)" - lets the file change where an existing model points.
- "delete models that are not in the file" - removes every model that the file does not list.

Doctor: choose **Doctor** and click **Run doctor**. You will see a health report about models and keys.

Full-record editing today (no web console): Export to XML, edit the file in Notepad (every `<model>` has its name, full model id, key NAME, roles, context and max output), Import it with the preview, then Apply. Existing models are not re-pointed unless you tick the box above.

## 10. When a status is red

1. Open **Models** from the tray menu and click **Refresh**.
2. Select the red row. Read the line under the table, or hover over the row.
   You will see: a reason, for example "last check 12:00 failed: no answer".
3. Check the key icon of that row.
   - Red icon: the key is missing. Add it (see "Keys"), then click **Refresh** and **Ping**.
   - Green icon: the key exists. The provider may be busy, or the key may be wrong or expired. Wait a minute and click **Ping** again.
4. Still red? Tick off **Enabled** and click **Save changes**. kiko will use another model. Tell the person who looks after kiko.
5. If every row is red, check kiko itself: tray menu, **Status**. If it says kiko is down, click **Start kiko**.
6. Open **Logs** (see below) and read the newest lines for the reason.

Do not ping again and again. Free models answer "too many requests" and then need a rest.

## 11. Where the logs are

1. Right-click the tray icon and click **Logs**.
   You will see: a window with the last 200 log lines, newest first. A **Refresh** button reads them again.
2. Log files on disk live in the folder `logs` inside the kiko program folder (for the chain: `data\logs`). If the native tray cannot start, it shows a small message box. The Tk and Python tray variants write the reason to `logs\tray-error.log` in their folder.
3. Log files never contain a key value. Do not send a whole log to anyone without reading it first.

The web console also has pages **Logs** and **Text log** (`http://127.0.0.1:4001`).

## 12. Providers

A **provider** (kiko calls it a backend) is a place where models live: NVIDIA, OpenRouter, opencode.ai, the local Claude
gateway, and so on. The **Providers...** item of the tray menu (just under Models) opens a window with one row per provider.

1. Right-click the tray icon and choose **Providers...**.
   You will see: the window "kiko - Providers" with the columns Name, Kind, Profile, Address, **Key**, Status and Models.
   Key says only **present** or **missing** (never the key itself). A red Status is a provider that did not answer; "disabled"
   is grey. "!c" after the profile means the provider may log or train on your data, so it is never used in a WORK chain.
2. **Add...** - fill in a new provider, or pick one from the catalogue list at the top (nvidia, gemini, groq, openai,
   openrouter, opencode, claude-comp, claude-personal): kiko then fills in the address, key name and profile itself and you
   only confirm. For your own provider: Name (lower case letters, digits, `-`), Kind (`openai_compat` = an https address,
   `local_proxy` / `cli_gateway` = an address on this PC), Base URL, Profile, and the **Key**: only the NAME of the key
   (for example `OPENROUTER_API_KEY`) or `/free/NAME`, `env:NAME`. Never type the key itself; add it in the Credential
   Manager (see "Keys"). A wrong value is refused with a red sentence and the cursor jumps to that box.
3. **Edit...** (or double-click, or Enter) - the same window; the name cannot change. Only the boxes you changed are sent.
4. **Test** (or F5) - kiko asks the provider for its model list once. The status line says "nvidia: ok, 88 ms, 3 models
   listed by the provider." in green, or "failed (...)" with the reason in red.
5. **Delete...** (or Del) - asks first. If models still use the provider, kiko says so and the tray asks once more:
   "Delete the provider and disable those models?" (the models stay in the list, switched off). A provider that kiko runs
   itself must be stopped first.
6. **Start** / **Stop** - only for providers that kiko manages (the local Claude gateway); greyed otherwise.
7. **Refresh** reloads the list. The Search box filters by name, kind, profile or address.

## Configuration (from the code, `tray/win/win_main.c`)

The native tray reads, strongest first: the environment (`KIKO_TRAY_COMMAND`, `KIKO_PORT`, `KIKO_API_TOKEN`; a tray started with another `KIKO_PORT` than 4000 may run next to the everyday one), then
`kiko-tray.ini` next to the exe (`command`, `port`, `token_file`; `%VAR%` is expanded in `token_file`), then the
defaults: port 4000, token file `api-token` in the `.kiko` folder of your user profile, and **no start command**
(Start then says so). The Settings window only shows these values.

## Screens (kiko-tray 0.1.0, Windows, 2026-12-12)

Tray menu (right-click the icon):

![Tray menu](screenshots/windows/tray-menu.png)

Not yet captured: the tray icon area itself (in Windows 11 the icon sits in the overflow flyout behind the chevron;
a real click is needed to open it), the Import and Doctor modes, Edit model (existing), the Delete confirmation.

| Screen | Image |
|---|---|
| Status (double-click the icon) | ![Status](screenshots/windows/01_Status.png) |
| Model classes | ![Model classes](screenshots/windows/02_Model_classes.png) |
| Keys (names only, values masked) | ![Keys](screenshots/windows/03_Keys.png) |
| Costs | ![Costs](screenshots/windows/04_Costs.png) |
| Settings (read-only) | ![Settings](screenshots/windows/05_Settings.png) |
| About | ![About](screenshots/windows/06_About.png) |
| Edit models | ![Edit models](screenshots/windows/07_Edit_models.png) |
| Logs | ![Logs](screenshots/windows/08_Logs.png) |
| Export / Import (Export mode) | ![Export / Import](screenshots/windows/09_Export_import.png) |
| Add model | ![Add model](screenshots/windows/10_Add_model.png) |
| Providers (list) | ![Providers](screenshots/windows/11_Providers.png) |
| Providers: Test ok | ![Providers test](screenshots/windows/12_Providers_test.png) |
| Providers: Add provider | ![Add provider](screenshots/windows/13_Add_provider.png) |
| Providers: delete while models use it | ![Delete in use](screenshots/windows/14_Providers_delete_in_use.png) |

The window frames show a thin black edge (a capture artefact). The user name in Status and Settings was replaced by "user".

## Quick reminders

- Save changes first, close afterwards. **Cancel** throws your edits away.
- Disable instead of delete.
- **Add model...** for a new model, double-click a name to edit it, **Delete...** to remove it.
- Never put a key into the tray, a chat or a file. Only the Windows Credential Manager gets it.
- Right-click the icon: **Models** to edit, **Keys** to see keys, **Logs** when something is wrong.
