# STATUS - tools/win

Purpose: portable Windows installer (stdlib only): targets kiko, kikolib, tray, tray-tk, tray-py; install,
uninstall, Start-menu shortcuts, and the chain launcher kiko_chain.py.

State: done
Evidence:
- git log -1: 339ade4 2026-12-04 "docs: one INSTALL.md procedure (Windows first); kiko_chain port env override"
- install.py:380-381 `TARGETS` = kikolib, kiko, tray, tray-tk, tray-py; 6 modules, about 1,590 lines.

What works:
- Files come from `git archive HEAD` (install.py:51-52), not the working tree; the rex gateway files from the
  separate rex repo at git HEAD (install.py:82-120, falls back to an older path at 117-120).
- kikolib from PyPI `>=0.3.1,<0.4` into a private venv (kiko_target.py:23); offline wheel or --kikolib-wheel; wheel is
  proven in a staging venv before the old install is touched (kiko_target.py:6-8).
- Rollback on failure (install.py:251 `inst.rollback()`); uninstall.py removes tree and shortcuts.
- Not verified: install/uninstall not run (they write to the home folder and need git/PyPI).

Missing / known gaps:
- Windows only for real use (winlnk.py uses COM; tests fake it on other systems).
- Depends on a separate rex repo at ~/rex by default (install.py:113); an install without it exits.
- Requires a committed tree: the tray sources come from HEAD, so uncommitted fixes do not install.
- Only tray-tk is stdlib; tray-py needs PyPI at install time (pystray, Pillow).
- install.py is 483 lines, with kiko_chain.py 400: near the 500-line file cap.

Docs accuracy: partly stale
- install.py docstring lists all five targets: matches code.
- docs/INSTALL.md:35 recommends tray-tk, correct; step 8 says native exe needs CI artifact: consistent.
- Tray users get: tray-tk by default; tray (native zip) needs win-kiko-tray.zip from CI; tray-py is a comparison variant.
- The rex-at-HEAD dependency is not stated in INSTALL.md step list (only in docstring).

Duplicates / overlaps: the legacy tray/pyproject.toml, tray/installer.cfg and tray/kiko_build_tray.py were removed in 0.4.0.

Next steps:
1. State the rex-repo requirement in INSTALL.md.
2. Run the install tests on a Windows machine and record the result.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added; usage lines compared with the install.py and kiko_chain.py docstrings; installer not run)
