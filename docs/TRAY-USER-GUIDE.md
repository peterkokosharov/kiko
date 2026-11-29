<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->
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
| Change name, upstream id, backend or provider, context, max out | Coming soon in the tray. Use the web console (see "Edit a model"). |
| Add a new model | Coming soon in the tray. Use the web console (see "Add a model"). |
| Delete a model | Coming soon in the tray. Use the web console (see "Delete or disable a model"). |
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
   You will see: a window called "kiko - Edit models" with a table, one row per model, and four buttons at the bottom: Save changes, Cancel, Refresh, Ping all.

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
- You cannot change Name, Context or Max out in this window. They are shown only.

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

Coming soon in the tray. Today use the kiko web console. It is a page in your browser.

1. Make sure kiko is running (see "Open the tray").
2. Open the web console. In the browser (Edge or Chrome) go to the address `http://127.0.0.1:4001`.
   You will see: a login page.
   If the page does not open, the web console is not running on your computer. Ask the person who installed kiko to start it.
3. Log in with the admin password. On the very first start the password is `admin`, and kiko will ask you to change it. Do that.
   You will see: the Dashboard.
4. Click **Models** in the top menu.
   You will see: the list of models, with an **Add model** button above it.
5. Click **Add model**.
   You will see: a form.
6. Fill in the form:
   - **Alias** - the short name you will use for the model.
   - **Provider** - choose it from the list.
   - **Model ID** - the provider's own id for the model.
   - **Primary class** and **Roles** - the job labels.
   - **API key name** (in the optional section "Override the provider's API base and key name") - leave it on "provider default" unless you know better.
   - **Context window** and **Max output** - numbers, or empty if you do not know them.
   - **Enabled** - tick it only when the key is already stored (see "Keys").
7. Click **Save**.
   You will see: you are back in the list and the new model is there.
8. Go to the tray, open **Models**, click **Refresh**, then click **Ping** on the new row.
   You will see: "ok" if everything is right.

Another way, for many models at once: Export, edit the file, Import with a check first (see "Export / Import").

## 6. Edit a model

The tray edits three things: Enabled, Roles and the key NAME. For everything else (name, upstream id, backend or provider, context, max out, thinking, price, timeout) use the web console.

In the tray, change the key NAME:

1. In the Edit models window, click the **Key** cell of the model once.
   You will see: the cell turns yellow.
2. Click it again (or press Enter).
   You will see: a small text box over the cell and, in the line under the table, "Key reference: ...".
3. Type the NAME of the key, for example `NVIDIA_API_KEY`. Never type the key itself.
   You will see: your text in the box.
4. Press Enter.
   You will see: the key icon turns green if kiko finds a key with that NAME, or red if it does not. Press Esc instead to cancel.

In the web console, change the whole record:

1. Open `http://127.0.0.1:4001` and log in (see "Add a model").
2. Click **Models**.
3. Click **Edit** on the row of the model.
   You will see: the same form as for a new model, filled in. The Alias cannot be changed.
4. Change what you need, then click **Save**.
   You will see: the list again, with the new values.

If you must change the Alias or the model itself, add a new model with the new name and delete the old one.

## 7. Delete or disable a model

Disable (safe, easy to undo), in the tray:

1. Open **Models** from the tray menu.
2. Remove the tick in the **Enabled** column of the model.
   You will see: a `*` after the name.
3. Click **Save changes**.
   You will see: the model is now off.

To switch it on again, tick the box and click **Save changes**. kiko first pings the model. If the ping fails, the model stays off and you see the reason.

Delete (cannot be undone), in the web console:

1. Open `http://127.0.0.1:4001`, log in, click **Models**.
2. Click **Delete** on the row of the model.
   You will see: the row is gone from the list.

Deleting is coming soon in the tray. When in doubt, disable instead of delete.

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

## Quick reminders

- Save changes first, close afterwards. **Cancel** throws your edits away.
- Disable instead of delete.
- Never put a key into the tray, a chat or a file. Only the Windows Credential Manager gets it.
- Right-click the icon: **Models** to edit, **Keys** to see keys, **Logs** when something is wrong.
