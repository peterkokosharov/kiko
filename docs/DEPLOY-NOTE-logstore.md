<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# Deploy note: kiko on the log store (live install `apps\kiko`)

Status: written 2026-12-18 for a later deploy; nothing here has been run on the live install.
Design: `docs/design/2026-12-17-log-store.md`. What changes for the owner: the stored text of every exchange moves out
of `kiko.db` into `data\logs\logs.db` (bounded: 35 days, 10 GB); kiko's own messages go to `data\logs\kiko-*.log`
(14 days, 64 MB; the console log of the chain only gets warnings); billing is never touched. `kiko.db` shrinks once
with `--compact`.

The chain (`kiko_chain.py`) runs kiko with `KIKO_CONFIG_DIR=<apps\kiko>\data`, `KIKO_DB_PATH=<apps\kiko>\data\kiko.db`,
`PYTHONPATH=<apps\kiko>\kiko-lite` and `venv\Scripts\python.exe -P -m kiko_lite`. Every command below sets the same, so
the migration finds the same `logs.ini` and writes the same `logs\` folder as the running kiko will.

## 0. Decision (owner): where the installer gets kikolib 0.5.1

kikolib 0.5.1 (the first with `logstore`; 0.4.0 and 0.5.0 were skipped and never published) is built in the repo, the installer now requires
`kikolib>=0.5.1,<0.6` and
refuses, with nothing changed, a kikolib that does not run this kiko. Nothing has been published. Choose one:

* **A. Publish to PyPI** (the release procedure of `docs/PUBLISHING-KIKOLIB.md`, after the release audit): the installer
  then fetches it by itself.
* **B. Install from a local wheel**, no publishing. Build it once in the kiko-src checkout (needs
  `pip install build hatchling`):
  ```
  python -m build --wheel gateway\kikolib --outdir dist
  ```
  This makes `dist\kikolib-0.5.1-py3-none-any.whl`; step 3 passes it with `--kikolib-wheel`.

## 1. Stop

```
python -I C:\Users\a1bg546136\apps\kiko\kiko_chain.py --stop
```
Quit the tray as well. Check that nothing listens on 4000 and 4100.

## 2. Back up

```
xcopy C:\Users\a1bg546136\apps\kiko C:\Users\a1bg546136\apps\kiko.bak-2026-12-18-logstore /E /I /H /Y
```
(the copy includes `data\kiko.db`, the only thing that cannot be rebuilt). Rollback = stop, delete `apps\kiko`, rename
the backup back.

## 3. Install

From the kiko-src checkout (the commit that has the logstore):
```
python tools\win\install.py kiko --kikolib-wheel dist\kikolib-0.5.1-py3-none-any.whl
```
(with choice A leave out `--kikolib-wheel`). `data\` is kept; the auth mode is kept (the installer says `auth: on`
or `auth: off`). If the bundle does not import on the kikolib, the installer stops before changing anything.

## 4. Migrate the old text (chain environment, installed code), proxy still stopped

Use ONE `cmd.exe` window for steps 4 and 5 (the `set` lines belong to that window):
```
set KIKO_CONFIG_DIR=C:\Users\a1bg546136\apps\kiko\data
set KIKO_DB_PATH=C:\Users\a1bg546136\apps\kiko\data\kiko.db
set PYTHONPATH=C:\Users\a1bg546136\apps\kiko\kiko-lite
set PYTHONDONTWRITEBYTECODE=1
C:\Users\a1bg546136\apps\kiko\venv\Scripts\python.exe -P -m kiko_lite migrate-logs
```
Expect, in this order: `migrate-logs: logs.ini C:\Users\a1bg546136\apps\kiko\data\logs.ini`, then
`migrate-logs: the text goes to C:\Users\a1bg546136\apps\kiko\data\logs\logs.db` (stop and fix the environment if either
path is somewhere else, for example under `~\.kiko`), then `N moved, M were already there, K older than the retention
deleted` and a `billing:` line whose row count and USD sum are the same before and after. It writes the default
`data\logs.ini` when there is none. It can be run again; a second run moves 0.

Shrink `kiko.db` (it is about 9 MB now, so this is optional; it locks the database, so only with the chain stopped):
```
C:\Users\a1bg546136\apps\kiko\venv\Scripts\python.exe -P -m kiko_lite migrate-logs --compact
```

## 5. Check the configuration (same cmd window as step 4)

```
C:\Users\a1bg546136\apps\kiko\venv\Scripts\python.exe -P -m kikolib.logstore.cli --app kiko show
```
`bodies` must be sqlite `...\data\logs\logs.db` (35 days, 10240 MB), `app` a file `...\data\logs\kiko.log`.

## 6. Start and look (the live chain runs no web UI, so the check is on the command line)

Start the chain (`kiko-chain.cmd` or the tray). Then:
* `http://127.0.0.1:4000/health` answers; send one request through the proxy.
* In the cmd window of steps 4 and 5:
  ```
  C:\Users\a1bg546136\apps\kiko\venv\Scripts\python.exe -P -m kikolib.logstore.cli --app kiko usage
  C:\Users\a1bg546136\apps\kiko\venv\Scripts\python.exe -P -m kikolib.logstore.cli --app kiko export %TEMP%\kiko-check.jsonl --backend bodies --since 2026-12-18
  ```
  `usage` shows `bodies: sqlite N records` (N grows with each request) and the `app` file with its segment count;
  `export` reports `exported N records` (the exchange you just sent is among them; the file is the same
  `logstore-1` jsonl a later archive uses). Both read the files through `LogReader`; they do not need the proxy.
* `data\logs\kiko-<date>-001.log` exists and `data\logs\kiko-lite.log` of the chain only gets warnings.
* After a day: `...python.exe -P -m kiko_lite purge-logs` prints `retention and size cap applied` per backend.

## 7. After it has proved itself

`[logs] retention_days`, `log_retention_days` and `file` in `data\kiko.toml` are ignored now and can be removed. Billing
rows are never deleted by any of this; the monthly billing close and the weekly archive of the bodies are phase 2.
