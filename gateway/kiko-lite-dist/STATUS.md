# STATUS - gateway/kiko-lite-dist

Purpose: packaging files for the PyPI distribution `kiko-lite` (wheel holds kiko_lite + kiko_runtime_lib only).

State: done
Evidence:
- `git log -1 -- gateway/kiko-lite-dist` = 332672a 2026-12-04 "README-PYPI: no_auth exposure note ..."
- files: `pyproject.toml` (57 lines), `README-PYPI.md`, `CHANGES.md` (one entry, 0.4.0), `LICENSE`

What works:
- `pyproject.toml:24,50-51` version comes from `kiko_runtime_lib.__version__` (0.4.0); wheel packages
  `kiko_lite`, `kiko_runtime_lib`; dependency `kikolib>=0.3.2,<0.4`; `requires-python >=3.12`.
- Built by `gateway/tools/kiko_lite_dist.py` (stages git-tracked files in a temp dir, so no second copy) and
  published by `.github/workflows/kiko-lite-pypi.yml:43,58` incl. a wheel smoke test of the README examples.
  Not built here (needs `build` + `hatchling`; would write files).

Missing / known gaps:
- `CHANGES.md` only lists 0.4.0; the repo root `CHANGELOG.md` says "Unreleased (planned 0.4.0)" (see root audit).
- Whether 0.4.0 is on PyPI could not be checked (no network).
- The wheel excludes `web/` and `spy/` (not shipped anywhere, see root audit) and the tray tools, so a pip user
  gets no tray or admin UI.

Docs accuracy: accurate (README-PYPI quick start matches `kiko_runtime_lib/__init__.py:28-35`; the smoke tool runs
the examples against the built wheel).

Duplicates / overlaps: `tools/kiko_lite_bundle.py` (portable zip) and `packaging/build-deb.sh` ship the same
packages by other routes; kikolib comes from PyPI here but from the source tree in the zip and .deb.

Next steps:
1. Align CHANGELOG.md with CHANGES.md once 0.4.0 is tagged.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README/STATUS pass; docs re-read against file lists, code not re-run)
