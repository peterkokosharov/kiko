<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# Deploy note: kiko on the log store (live install `apps\kiko`)

Status: written 2026-12-18 for a later deploy; nothing here has been run on the live install.
Design: `docs/design/2026-12-17-log-store.md`. What changes for the owner: the stored text of every exchange moves out
of `kiko.db` into `data\logs\logs.db` (bounded: 35 days, 10 GB); kiko's own messages go to `data\logs\kiko-*.log`
(14 days, 64 MB); billing is never touched. `kiko.db` shrinks once, with `--compact`.

The chain (`kiko_chain.py`) runs kiko with `KIKO_CONFIG_DIR=<apps\kiko>\data`, `KIKO_DB_PATH=<apps\kiko>\data\kiko.db`,
`PYTHONPATH=<apps\kiko>\kiko-lite` and `venv\Scripts\python.exe -P -m kiko_lite`. Every command below sets the same, so
the migration finds the same `logs.ini` and writes the same `logs\` folder as the running kiko will.

## 0. Prerequisite: a kikolib that has `logstore`

The installer puts `kikolib>=0.3.1,<0.4` from PyPI into `apps\kiko\venv`. PyPI 0.3.2 has no `logstore`; the new kiko
cannot start on it. Before step 3 one of these must be true (owner decision, needs the release audit):

* kikolib 0.4.0 (with `logstore`) is built, audited and the pin in `tools\win\kiko_target.py` is raised to
  `>=0.4,<0.5`; then install with `--kikolib-wheel dist\kikolib-0.4.0-py3-none-any.whl` (offline) or from PyPI.

Until then do not deploy; the repo is ready, the installed venv is not.

## 1. Stop

```
python -I C:\Users\a1bg546136\apps\kiko\kiko_chain.py --stop
```
Quit the tray as well. Check that nothing listens on 4000 and 4100.

## 2. Back up

```
xcopy C:\Users\a1bg546136\apps\kiko C:\Users\a1bg546136\apps\kiko.bak-2026-12-18-logstore /E /I /H /Y
```
(the copy includes `data\kiko.db`, the only thing that cannot be rebuilt). Rollback = stop, delete `apps\kiko`, rename the
backup back.

## 3. Install

From the kiko-src checkout (the commit that has the logstore):
```
python tools\win\install.py kiko --kikolib-wheel dist\kikolib-0.4.0-py3-none-any.whl
```
`data\` is kept; the auth mode is kept (the installer says `auth: on` or `auth: off`).

## 4. Migrate the old text (chain environment, installed code), proxy still stopped

In `cmd.exe`:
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

Shrink `kiko.db` (the 5 GB file becomes small; locks the database, so only now, with the chain stopped):
```
C:\Users\a1bg546136\apps\kiko\venv\Scripts\python.exe -P -m kiko_lite migrate-logs --compact
```

## 5. Check the configuration

```
C:\Users\a1bg546136\apps\kiko\venv\Scripts\python.exe -P -m kikolib.logstore.cli --app kiko show
```
`bodies` must be sqlite `...\data\logs\logs.db` (35 days, 10240 MB), `app` a file `...\data\logs\kiko.log`.

## 6. Start and look

Start the chain (`kiko-chain.cmd` or the tray). Then:
* `http://127.0.0.1:4000/health` answers; send one request through the proxy.
* The web page "Text log" (`/responses`) shows it, and the migrated old ones.
* `data\logs\logs.db` and `data\logs\kiko-<date>-001.log` exist; the console log `data\logs\kiko-lite.log` of the chain
  now only gets warnings.
* After a day: `...python.exe -P -m kiko_lite purge-logs` prints `retention and size cap applied` per backend.

## 7. After it has proved itself

`[logs] retention_days`, `log_retention_days` and `file` in `data\kiko.toml` are ignored now and can be removed. Billing
rows are never deleted by any of this; the monthly billing close and the weekly archive of the bodies are phase 2.
