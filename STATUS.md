# STATUS - kiko (root)

State of branch `main` after the 0.4.0 clean-up (2026-12-06; part 1 removed the dead files and set the versions, part 2
refreshed the docs). Every folder with source or docs has its own STATUS file (the table below links them). Where a
folder is hash-checked or shipped as a package, its STATUS file sits next to it as a sidecar (`<folder>.STATUS.md`) or
as a section in the parent STATUS file.

## 1. Map: what lives where

| Area | Supported (in use, shipped) | Experimental / not shipped | Removed in 0.4.0 |
|---|---|---|---|
| Gateway | `gateway/kiko_lite`, `gateway/kiko_runtime_lib`, `gateway/kikolib` (0.3.2, own PyPI package), `gateway/tools`, `gateway/kiko-lite-dist` | `gateway/examples` (assembly demo) | `gateway/deb`, `kiko_build.py`, `installer.cfg`, `install.sh`, `kiko.service`, the vendored LiteLLM tests (about 4,000 files), the dead full-proxy test modules |
| Web front-ends | `/ui` status page in `kiko_lite/ui.py` | `web/` (admin UI), `spy/` (log viewer): code complete, shipped nowhere | - |
| Native trays | `tray/common`, `tray/win` (the reference), `tray/gtk3` (ported 2026-12-05, with gaps) | `tray/qt6`, `tray/mac`, `tray/tqt3`: never compiled, no CI | `tray/kiko_tray_linux.c`, `kiko_tray.py`, `pyproject.toml`, `installer.cfg`, `kiko_build_tray.py` |
| Python trays | `tray/tk` + `tray/wincore` (`tray-tk`) | `tray/python` = `winapp.py` + `launcher.py` (`tray-py`, comparison variant, needs PyPI at install) | the old pystray tray (`app.py`, `control.py`, ...) and `dialogs/` |
| Install / packaging | `tools/win` (Windows portable), `packaging/build-deb.sh`, `packaging/build-tray-gtk3-deb.sh` | `packaging/pkgkit` (0.1.0, Windows only, the installer does not use it) | - |
| Rust kernel | - | `rust/src`, `rust/python/kikokernel`: S01-S13 built and gated on a home box, used by nothing in the gateway | - |
| Embedded | - | `embedded/libkiko` (early C library with unit tests), `embedded/openwrt` (skeleton); the `embedded/src` daemon does not build | - |
| Docs | INSTALL.md, WINDOWS-PORTABLE-INSTALL.md, clients/, tray user guides, `docs/gateway/site` | most of `docs/design`, `docs/proposals`, `docs/research` are dated notes (history) | `docs/gateway/DEV.md`, `STRIP-MANIFEST.md`, LiteLLM-era diagrams, `kikolib/INVENTORY.md` |

What ships where:
- Linux `.deb kiko` 0.4.0 (python3 >= 3.12): kikolib, kiko_lite, kiko_runtime_lib and tray/tools (`packaging/build-deb.sh`).
- Linux `.deb kiko-tray-gtk3` 0.4.0: the CMake GTK3 tray.
- Windows portable install (`tools/win/install.py`): kikolib from PyPI (`>=0.3.1,<0.4`), the kiko-lite bundle built from
  git HEAD, gateway files from a separate repository at its git HEAD, the native, tk and pystray trays.
- PyPI: `kikolib` (0.3.2) and `kiko-lite` wheels, built by tag-triggered workflows.
- Shipped nowhere: `web/`, `spy/`, `rust/`, `embedded/`, qt6/mac/tqt3 trays.

## 2. Parts and state

| Part | State | STATUS file |
|---|---|---|
| gateway (root files) | done: only config samples (used as test fixtures) left at the root | [gateway/STATUS.md](gateway/STATUS.md) |
| gateway/kiko_lite (+providers) | done; the model dialog is marked WIP | [gateway/kiko_lite.STATUS.md](gateway/kiko_lite.STATUS.md) |
| gateway/kiko_runtime_lib | done | [gateway/kiko_runtime_lib.STATUS.md](gateway/kiko_runtime_lib.STATUS.md) |
| gateway/kikolib | done (0.3.2) | [gateway/kikolib.STATUS.md](gateway/kikolib.STATUS.md) |
| gateway/kiko-lite-dist | done | [gateway/kiko-lite-dist/STATUS.md](gateway/kiko-lite-dist/STATUS.md) |
| gateway/tools | partial: 7 live tools, 1 doubtful | [gateway/tools/STATUS.md](gateway/tools/STATUS.md) |
| gateway/demos/kikolib, gateway/examples | done | [demos](gateway/demos/kikolib/STATUS.md), [examples](gateway/examples/STATUS.md) |
| gateway/tests (kiko/) | done: only live tests; 1,859 collected | [gateway/tests/STATUS.md](gateway/tests/STATUS.md) |
| web, web/static | partial: shipped nowhere | [web/STATUS.md](web/STATUS.md), [web/static/STATUS.md](web/static/STATUS.md) |
| spy | partial: shipped nowhere | [spy/STATUS.md](spy/STATUS.md) |
| tray (root, feature matrix) | partial | [tray/STATUS.md](tray/STATUS.md) |
| tray/common (+tests) | done | [tray/common/STATUS.md](tray/common/STATUS.md), [tests](tray/common/tests/STATUS.md) |
| tray/win | done (the reference) | [tray/win/STATUS.md](tray/win/STATUS.md) |
| tray/gtk3 (+docs) | supported; known gaps | [tray/gtk3/STATUS.md](tray/gtk3/STATUS.md), [docs](tray/gtk3/docs/STATUS.md) |
| tray/qt6, tray/mac | experimental: never built | [qt6](tray/qt6/STATUS.md), [mac](tray/mac/STATUS.md) |
| tray/tqt3 (+src, tests) | experimental; own code base | [tqt3](tray/tqt3/STATUS.md), [src](tray/tqt3/src/STATUS.md), [tests](tray/tqt3/tests/STATUS.md) |
| tray/python (+tests) | partial: comparison variant (winapp) | [python](tray/python/STATUS.md), [tests](tray/python/tests/STATUS.md) |
| tray/tk (+tests), tray/wincore | done | [tk](tray/tk/STATUS.md), [tests](tray/tk/tests/STATUS.md), [wincore](tray/wincore/STATUS.md) |
| tray/tools | partial | [tray/tools.STATUS.md](tray/tools.STATUS.md) |
| tools (+tests) | partial: run_tests covers no rust/embedded/qt6/mac/tqt3 | [tools/STATUS.md](tools/STATUS.md), [tests](tools/tests/STATUS.md) |
| tools/win (+tests) | done | [tools/win/STATUS.md](tools/win/STATUS.md), [tests](tools/win/tests/STATUS.md) |
| packaging (+tests) | partial: no test for the .deb builds | [packaging/STATUS.md](packaging/STATUS.md), [tests](packaging/tests/STATUS.md) |
| packaging/pkgkit | partial (0.1.0, Windows only) | [packaging/pkgkit.STATUS.md](packaging/pkgkit.STATUS.md) |
| rust (+ the kit folders as sections) | experimental: S01-S13 built, lib-kit not started | [rust/STATUS.md](rust/STATUS.md) |
| rust/src (+ffi, server), rust/python/kikokernel, rust/docs | experimental | [src](rust/src/STATUS.md), [ffi](rust/src/ffi/STATUS.md), [server](rust/src/server/STATUS.md), [kikokernel](rust/python/kikokernel/STATUS.md), [docs](rust/docs/STATUS.md) |
| embedded (+ docs section) | experimental: the daemon does not build | [embedded/STATUS.md](embedded/STATUS.md) |
| embedded/libkiko (+include, src, tests) | experimental | [libkiko](embedded/libkiko/STATUS.md), [include](embedded/libkiko/include/kiko/STATUS.md), [src](embedded/libkiko/src/STATUS.md), [tests](embedded/libkiko/tests/STATUS.md) |
| embedded/src, openwrt, service, scripts, tests | partial / stale / duplicate / stub | [src](embedded/src/STATUS.md), [openwrt](embedded/openwrt/STATUS.md), [service](embedded/service/STATUS.md), [scripts](embedded/scripts/STATUS.md), [tests](embedded/tests/STATUS.md) |
| docs (root) + README/CHANGELOG/TESTING | partial | [docs/STATUS.md](docs/STATUS.md) |
| docs sub-folders | clients/design/site/tray/macos partial; proposals/research are history; gateway docs and kikolib guide current; schema done | [clients](docs/clients/STATUS.md), [design](docs/design/STATUS.md), [gateway](docs/gateway/STATUS.md), [kikolib](docs/gateway/kikolib/STATUS.md), [site](docs/gateway/site/STATUS.md), [proposals](docs/proposals/STATUS.md), [research](docs/research/STATUS.md), [tray](docs/tray/STATUS.md), [macos](docs/macos/STATUS.md), [schema](docs/schema/STATUS.md) |
| .github | partial | section 5 below |

## 3. Open problems, by priority

1. **Test coverage gaps.** `tools/run_tests.py` now counts every error as a failure (no "stale" bucket), but rust/,
   embedded/, qt6, mac and tqt3 are covered by neither run_tests nor CI. `test-results.txt` is from before the clean-up
   and must be regenerated by a full run (about 20 minutes on Windows).
2. **Trays at different levels.** win/ is the reference. gtk3/ has known gaps (no Delete key, no double-click, no DPI
   handling, no start-command setting). qt6/mac/tqt3 were never compiled and have no Export/Import and no model form;
   they are marked experimental.
3. **The Windows install is not self-contained.** It copies gateway files from a second repository at its moving git
   HEAD (`tools/win/install.py:110-120`).
4. **kikolib versions.** Windows takes kikolib `>=0.3.1` from PyPI while the .deb copies 0.3.2 from source; the
   `lite-pypi` test suite pins 0.3.1. kikolib stays 0.3.2; its 0.4.0 will bring a native Rust version of some
   components (usable on Linux and FreeBSD).
5. **One contract, four implementations.** kikolib (Python), `embedded/libkiko` (C), `rust/src` and the tray's own C
   HTTP/JSON. Only Rust is checked against kikolib (golden files). There are two YAML readers (`kikolib/yaml_utils.py`
   and `kiko_lite/yaml_lite.py`).
6. **Three web front-ends** (`web/`, `kiko_lite/ui.py`, `spy/`). Only `/ui` ships, and no doc names the intended one.
7. **Docs.** Three Linux install guides overlap (`docs/INSTALL-LINUX-DETAILS.md`, `docs/install-mint.md`,
   `docs/gateway/LINUX-INSTALL.md`). Older design and site pages still tell the LiteLLM / kiko-full history on purpose.
8. **Unfinished threads.** The model dialog is marked "WIP, not deployed". Local branch `refactor/cli-complexity` is
   far behind main. The lib-kit round has not started (no `rust/KIT_START`). CI trigger branch `rust-lib` does not exist.
9. **Mixed header formats.** Some files use `LLM:`, the rule is `AI models:`; `tools/check_ai_header.py` accepts both.

## 4. Done in the 0.4.0 clean-up

- Dead files removed (LiteLLM-era gateway files, vendored test tree, old pystray tray, old tray root files, old docs of
  the fork); versions set to 0.4.0 with Python >= 3.12; kikolib stays 0.3.2.
- Test run made honest; docs, READMEs and these STATUS files refreshed; qt6/mac/tqt3, rust and embedded marked
  experimental; the 28 embedded C files got their `AI models:` line (test_ai_header green).
- Still to do before a tag: a full test run and a fresh `test-results.txt`; an independent audit of everything since
  the last tag.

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
- Gaps: no job builds qt6, mac, tqt3 (experimental), embedded or the .deb packages; rust only on `rust-lib`; macOS builds no native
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
