<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# tools/win

Portable Windows installer, standard library only. Run from the repo root (files come from `git archive HEAD`, so commit first):
```
python -I tools/win/install.py kiko [--dest DIR] [--rex-src DIR] [--kikolib-wheel WHL] [--auth | --no-auth]
python -I tools/win/install.py tray-tk [--dest DIR] [--kiko DIR]     # also: tray (native zip), tray-py, kikolib
python -I <DIR>/uninstall.py [--purge]
```
| File | What |
|---|---|
| `install.py` | targets kikolib, kiko, tray, tray-tk, tray-py; rollback on failure |
| `kiko_target.py` | private venv with kikolib from PyPI, auth mode |
| `kiko_chain.py` | starts the gateway (4100) and kiko-lite (4000); `--init`, `--stop`, `--detach` |
| `portable.py`, `uninstall.py`, `winlnk.py` | install record and verify; uninstaller copied into the app folder; .lnk shortcuts via COM |

Needs Windows for real use, git, and PyPI (or a wheel). Dependency to know: the kiko target copies gateway files from a
separate rex repo at git HEAD (default `~/rex`). Procedure for humans: `docs/INSTALL.md`, `docs/WINDOWS-PORTABLE-INSTALL.md`.
Tests: `tests/` (see its README). The installer itself was not run on 2026-12-12. State: [STATUS.md](STATUS.md).
