# STATUS - kiko (root)

Read-only audit of branch `main` at `d841ded` (2026-12-06). Every folder with source or docs has its own STATUS file
(the table below links them). Where a folder is hash-checked or shipped as a package, its STATUS file sits next to it
as a sidecar (`<folder>.STATUS.md`) or as a section in the parent STATUS file.

## 1. Map: what lives where

| Area | Live (in use, shipped) | Stale (works or exists, docs or versions behind) | Dead (nothing uses it) |
|---|---|---|---|
| Gateway | `gateway/kiko_lite`, `gateway/kiko_runtime_lib`, `gateway/kikolib`, `gateway/tools`, `gateway/kiko-lite-dist` | `gateway/tests/kiko` (about 1/4 of the tests are dead) | `gateway/deb`, `gateway/kiko_build.py`, `installer.cfg`, `install.sh`, `kiko.service`, `kiko-config.yaml`, `kiko-sample.yaml`, about 4076 vendored LiteLLM test files in `gateway/tests/` |
| Web front-ends | `/ui` status page in `kiko_lite/ui.py` | `web/` (admin UI), `spy/` (log viewer): code complete, shipped nowhere | - |
| Native trays | `tray/common`, `tray/win` (the reference), `tray/gtk3` (ported later, with gaps) | `tray/qt6`, `tray/mac`, `tray/tqt3`: latest changes never compiled, no CI | `tray/kiko_tray_linux.c`, `tray/kiko_tray.py`, `tray/pyproject.toml`, `tray/installer.cfg`, `tray/kiko_build_tray.py` |
| Python trays | `tray/tk` + `tray/wincore`, `tray/python/winapp.py` | - | old pystray tray in `tray/python` (`app.py`, `control.py`, ...) and `tray/python/dialogs/` |
| Install / packaging | `tools/win` (Windows portable), `packaging/build-deb.sh`, `packaging/build-tray-gtk3-deb.sh` | `packaging/pkgkit` (0.1.0, Windows only, the installer does not use it) | - |
| Rust kernel | `rust/src`, `rust/python/kikokernel`: built and gated on a home box, used by nothing in the gateway | `rust/README.md`, `rust/docs/PLAN.md` ("no code yet") | - |
| Embedded | `embedded/libkiko`: early C library with unit tests | `embedded/README.md` ("plan only"), `embedded/openwrt` (skeleton) | `embedded/src` daemon does not build; `embedded/service` duplicates `embedded/openwrt/files` |
| Docs | INSTALL.md, WINDOWS-PORTABLE-INSTALL.md, clients/, tray user guides | most of `docs/gateway/` (LiteLLM era), three Linux install guides | `docs/gateway/kikolib/INVENTORY.md` |

What ships where:
- Linux `.deb kiko` 0.3.0: kikolib, kiko_lite, kiko_runtime_lib and tray/tools (`packaging/build-deb.sh:40-43`).
- Linux `.deb kiko-tray-gtk3` 0.1.0: the CMake GTK3 tray.
- Windows portable install (`tools/win/install.py`): kikolib from PyPI (`>=0.3.1,<0.4`), the kiko-lite bundle built from
  git HEAD, gateway files from a separate repository at its git HEAD, the native, tk and pystray trays.
- PyPI: `kikolib` and `kiko-lite` wheels, built by tag-triggered workflows.
- Shipped nowhere: `web/`, `spy/`, `rust/`, `embedded/`, qt6/mac/tqt3 trays.

## 2. Parts and state

| Part | State | STATUS file |
|---|---|---|
| gateway (root files) | partial: live packages inside, root files dead | [gateway/STATUS.md](gateway/STATUS.md) |
| gateway/kiko_lite (+providers) | done; the model dialog is marked WIP | [gateway/kiko_lite.STATUS.md](gateway/kiko_lite.STATUS.md) |
| gateway/kiko_runtime_lib | done | [gateway/kiko_runtime_lib.STATUS.md](gateway/kiko_runtime_lib.STATUS.md) |
| gateway/kikolib | done, with doc debt | [gateway/kikolib.STATUS.md](gateway/kikolib.STATUS.md) |
| gateway/kiko-lite-dist | done | [gateway/kiko-lite-dist/STATUS.md](gateway/kiko-lite-dist/STATUS.md) |
| gateway/tools | partial: 7 live tools, 2 legacy | [gateway/tools/STATUS.md](gateway/tools/STATUS.md) |
| gateway/demos/kikolib | done | [gateway/demos/kikolib/STATUS.md](gateway/demos/kikolib/STATUS.md) |
| gateway/examples | done | [gateway/examples/STATUS.md](gateway/examples/STATUS.md) |
| gateway/deb | dead | [gateway/deb/STATUS.md](gateway/deb/STATUS.md) |
| gateway/tests (kiko/ + vendored) | partial: about 1/4 of tests/kiko dead; vendored tree dead | [gateway/tests/STATUS.md](gateway/tests/STATUS.md) |
| web, web/static | partial: shipped nowhere | [web/STATUS.md](web/STATUS.md), [web/static/STATUS.md](web/static/STATUS.md) |
| spy | partial: untouched since 2026-11-09, shipped nowhere | [spy/STATUS.md](spy/STATUS.md) |
| tray (root, feature matrix) | partial | [tray/STATUS.md](tray/STATUS.md) |
| tray/common (+tests) | done | [tray/common/STATUS.md](tray/common/STATUS.md), [tests](tray/common/tests/STATUS.md) |
| tray/win | done (the reference) | [tray/win/STATUS.md](tray/win/STATUS.md) |
| tray/gtk3 (+docs) | partial; docs stale | [tray/gtk3/STATUS.md](tray/gtk3/STATUS.md), [docs](tray/gtk3/docs/STATUS.md) |
| tray/qt6, tray/mac | stale: never built | [qt6](tray/qt6/STATUS.md), [mac](tray/mac/STATUS.md) |
| tray/tqt3 (+src, tests) | partial; own code base | [tqt3](tray/tqt3/STATUS.md), [src](tray/tqt3/src/STATUS.md), [tests](tray/tqt3/tests/STATUS.md) |
| tray/python (+dialogs, tests) | partial; dialogs dead | [python](tray/python/STATUS.md), [dialogs](tray/python/dialogs/STATUS.md), [tests](tray/python/tests/STATUS.md) |
| tray/tk (+tests), tray/wincore | done | [tk](tray/tk/STATUS.md), [tests](tray/tk/tests/STATUS.md), [wincore](tray/wincore/STATUS.md) |
| tray/tools | partial | [tray/tools.STATUS.md](tray/tools.STATUS.md) |
| tools (+tests) | partial: run_tests coverage gaps | [tools/STATUS.md](tools/STATUS.md), [tests](tools/tests/STATUS.md) |
| tools/win (+tests) | done | [tools/win/STATUS.md](tools/win/STATUS.md), [tests](tools/win/tests/STATUS.md) |
| packaging (+tests) | partial: version mismatches | [packaging/STATUS.md](packaging/STATUS.md), [tests](packaging/tests/STATUS.md) |
| packaging/pkgkit | partial (0.1.0, Windows only) | [packaging/pkgkit.STATUS.md](packaging/pkgkit.STATUS.md) |
| rust (+ the kit folders as sections) | partial: S01-S13 built, lib-kit not started | [rust/STATUS.md](rust/STATUS.md) |
| rust/src (+ffi, server), rust/python/kikokernel, rust/docs | partial | [src](rust/src/STATUS.md), [ffi](rust/src/ffi/STATUS.md), [server](rust/src/server/STATUS.md), [kikokernel](rust/python/kikokernel/STATUS.md), [docs](rust/docs/STATUS.md) |
| embedded (+ docs section) | partial: the daemon does not build | [embedded/STATUS.md](embedded/STATUS.md) |
| embedded/libkiko (+include, src, tests) | partial | [libkiko](embedded/libkiko/STATUS.md), [include](embedded/libkiko/include/kiko/STATUS.md), [src](embedded/libkiko/src/STATUS.md), [tests](embedded/libkiko/tests/STATUS.md) |
| embedded/src, openwrt, service, scripts, tests | partial / stale / duplicate / stub | [src](embedded/src/STATUS.md), [openwrt](embedded/openwrt/STATUS.md), [service](embedded/service/STATUS.md), [scripts](embedded/scripts/STATUS.md), [tests](embedded/tests/STATUS.md) |
| docs (root) + README/CHANGELOG/TESTING | partial | [docs/STATUS.md](docs/STATUS.md) |
| docs sub-folders | clients/design/site/tray/macos partial; gateway/dev/diagrams/proposals/research stale; schema done | [clients](docs/clients/STATUS.md), [design](docs/design/STATUS.md), [gateway](docs/gateway/STATUS.md), [dev](docs/gateway/dev/STATUS.md), [diagrams](docs/gateway/diagrams/STATUS.md), [kikolib](docs/gateway/kikolib/STATUS.md), [site](docs/gateway/site/STATUS.md), [proposals](docs/proposals/STATUS.md), [research](docs/research/STATUS.md), [tray](docs/tray/STATUS.md), [macos](docs/macos/STATUS.md), [schema](docs/schema/STATUS.md) |
| .github | partial | section 5 below |

## 3. Cross-cutting problems, by priority

1. **The tests look greener than they are.** `tools/run_tests.py:30-33` counts 142 tests as "stale" (they need litellm
   or fastapi, or removed web-ui/dist files), so the run reads PASS. About 25 kiko test modules are dead. About 4076
   vendored LiteLLM test files are never run. `test-results.txt` is from commit 54a9355 (2026-11-29), about 200
   commits ago. rust/, embedded/, qt6, mac and tqt3 are covered by neither run_tests nor CI.
2. **Seven tray implementations at different levels.** win/ is the reference. gtk3/ was ported from it on 2026-12-05
   with known gaps (no Delete key, no double-click, no DPI handling, no start-command setting). qt6/mac/tqt3 were never
   compiled and have no Export/Import and no model form. Old duplicates sit at the tray root and in `tray/python`.
   Docs disagree on whether gtk3 ever ran (`docs/BUILD.md:4` vs `tray/gtk3/README.md`).
3. **Versions disagree.** The .deb is 0.3.0 but ships kiko_runtime_lib 0.4.0. It depends on python3 >= 3.10, while
   kikolib needs 3.11 and kiko-lite needs 3.12. Windows takes kikolib >= 0.3.1 from PyPI while the .deb copies 0.3.2
   from source. The CHANGELOG tag list is stale.
4. **The Windows install is not self-contained.** It copies gateway files from a second repository at its moving git
   HEAD (`tools/win/install.py:110-120`).
5. **LiteLLM-era leftovers.** Gateway root files, `gateway/deb`, the vendored tests, most of `docs/gateway/` (DEV,
   diagrams, STRIP-MANIFEST), and old fixtures in `tests/kiko/conftest.py`.
6. **Front pages describe the wrong state.** `rust/README.md` says "no code yet" although S01-S13 are built.
   `embedded/README.md` and the root README say "plan only" although code exists. There are three Linux install guides.
   The README tray table lists `tray/tk` twice.
7. **One contract, four implementations.** kikolib (Python), `embedded/libkiko` (C), `rust/src` and the tray's own C
   HTTP/JSON. Only Rust is checked against kikolib (golden files). There are two YAML readers (`kikolib/yaml_utils.py`
   and `kiko_lite/yaml_lite.py`). The Python kikolib itself has a single source in this repo.
8. **Three web front-ends** (`web/`, `kiko_lite/ui.py`, `spy/`). Only `/ui` ships, and no doc names the intended one.
9. **Unfinished threads.**
   - The model dialog is marked "WIP, not deployed" (2b63b38).
   - Local branch `refactor/cli-complexity` is 24 commits ahead of main and 228 behind.
   - The lib-kit round has not started (no `rust/KIT_START`); round 4 kit commits are untagged.
   - CI trigger branch `rust-lib` does not exist.
10. **Mixed header formats.** Some files use `LLM:`, the rule is `AI models:`; `tools/check_ai_header.py` accepts both.
   One public doc names a private internal tool (`docs/proposals/2026-11-27-tray-models-panel-edit.md:23`).

## 4. Freeze checklist

Must fix before freeze:
1. Remove the private tool name from `docs/proposals/2026-11-27-tray-models-panel-edit.md:23`.
2. Make the test run honest. Remove or fix the dead kiko test modules, and make run_tests fail on stale results that
   are not on a reviewed list. Re-run it and commit a fresh `test-results.txt`. Ask the kit owner first, because the kit
   freezes `gateway/tests/kiko`.
3. Align versions in one place: .deb version vs kiko_runtime_lib, the python3 floor (3.12) in .deb, README and docs,
   one kikolib version for Windows (PyPI pin) and Linux, and the CHANGELOG tags.
4. Correct the front pages: root README (components, tray table, embedded), `rust/README.md`, `embedded/README.md`,
   `web/README.md` (old web-ui), and the gtk3 status in BUILD.md, GUI-LAYER.md and gtk3/README.
5. Mark qt6, mac and tqt3 as "experimental, never built" in the README, or build each once and add CI.
6. Pin the external gateway files of the Windows installer (commit or vendored copy) instead of reading git HEAD.

Can wait:
- Close the gtk3 gaps against win/. Decide yaml_utils vs yaml_lite. Split the oversized kiko_lite files.
- Decide where web/ and spy/ ship, or retire them.
- Decide what the Rust kernel is for (replace kikolib on Unix, or stay a prototype); then tag the kit and set KIT_START.
- Build embedded `kiko_wrtd` and add CI for libkiko; add golden checks against kikolib.
- Merge or drop `refactor/cli-complexity`. Pick one header format and make the checker strict.

Delete (after a last grep, and after the tests that name them are cleaned):
- `gateway/deb/`, `gateway/kiko_build.py`, `gateway/installer.cfg`, `gateway/install.sh`, `gateway/kiko.service`,
  `gateway/kiko-config.yaml`, `gateway/kiko-sample.yaml`.
- The vendored LiteLLM tree in `gateway/tests/` (everything except `kiko/`), and the dead modules in `tests/kiko`.
- `tray/kiko_tray_linux.c`, `tray/kiko_tray.py`, `tray/pyproject.toml`, `tray/installer.cfg`, `tray/kiko_build_tray.py`.
- The old pystray tray in `tray/python` (`app.py`, `control.py`, `config.py`, `backend.py`, `roles.py`, `logs.py`,
  `dialogs/`) with its tests.
- One copy of `embedded/service` vs `embedded/openwrt/files`; `docs/gateway/kikolib/INVENTORY.md`. Fold
  `docs/install-mint.md` and `docs/gateway/LINUX-INSTALL.md` into the INSTALL docs.
- Keep `rust/bug-pickle.md` and `rust/deev-seek-v4.1.md`: the kit's `check_audit.py` reads them.

## 5. CI (.github)

Five GitHub Actions workflows. `.github/` is hash-checked by the kit, so no file may be added there.
State: partial. `git log -1 -- .github` = 50929ba 2026-12-05 (kernel kit fixes).
- `tests.yml:8-31`: runs on every push and pull request, on ubuntu, windows and macos with Python 3.12, and calls
  `tools/run_tests.py`. A second job builds and ctests the GTK3 tray only (`tests.yml:47-64`).
- `win-tray.yml:5-31`: workflow_dispatch, and push on `tray/**`. Builds the CMake x64 tray on windows-latest, runs
  ctest, and uploads the exe as an artifact.
- `kikolib-pypi.yml`, `kiko-lite-pypi.yml`: tag-triggered (`kikolib-vX.Y.Z`, `kiko-lite-vX.Y.Z`); the tag must equal
  the module version. Manifest check (`kikolib-pypi.yml:39`), build, twine check, publish.
- `kernel-gates.yml:28-30`: push on branch `rust-lib` only (that branch does not exist yet). It judges every new commit
  of the push against the kit.
- Gaps: no job builds qt6, mac, tqt3, embedded or the .deb packages; rust only on `rust-lib`; macOS builds no native
  tray.
- Not verified: whether the workflows pass on GitHub (no network); none were run.

## 6. Placement rules for these STATUS files

- No STATUS file may go inside `.github/`, `rust/lib-kit`, `rust/tests`, `rust/container`, `rust/service`,
  `rust/tools`, `gateway/tests/kiko`, `gateway/kikolib`, `packaging/pkgkit` (hash-checked), or inside
  `gateway/kiko_lite`, `gateway/kiko_runtime_lib`, `tray/tools` (shipped as packages). Those parts use sidecars or
  sections.
- `embedded/docs/STATUS.md` is the embedded project's own log, not an audit file.
- Commit all STATUS files in one commit before the next reviewer `KIT:` commit and `kiko-kit-*` tag. Never commit
  them on a branch after `rust/KIT_START` exists, because every later commit there must be a kit executor commit.

Audited: 2026-12-06, read-only; evidence = file:line / git log
