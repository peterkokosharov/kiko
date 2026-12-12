# kiko

**Install, start, stop, uninstall: [`docs/INSTALL.md`](docs/INSTALL.md)** (one step-by-step procedure, Windows first).

Personal AI gateway and system tray front-end.

## Install

```bash
git clone https://github.com/peterkokosharov/kiko.git ~/kiko
cd ~/kiko && bash tray/tools/kiko install
kiko doctor
```

No sudo for the install itself; keys go into the desktop keyring. For `.deb` packages:

```bash
bash packaging/build-deb.sh           # gateway -> kiko_0.4.0_all.deb
bash packaging/build-tray-gtk3-deb.sh # GTK3 tray -> kiko-tray-gtk3_0.4.0_amd64.deb
sudo apt install -y ./dist/kiko_0.4.0_all.deb ./dist/kiko-tray-gtk3_0.4.0_amd64.deb
```

Windows portable install (no admin, everything in `%USERPROFILE%\apps`):
`python -I tools/win/install.py kiko [--auth | --no-auth]` - kikolib (`>=0.3.1,<0.4`) comes from PyPI into a
private venv `apps\kiko\venv` (offline: a `kikolib-*.whl` next to `install.py` or `--kikolib-wheel`). Details:
[`docs/WINDOWS-PORTABLE-INSTALL.md`](docs/WINDOWS-PORTABLE-INSTALL.md).

See [`docs/INSTALL.md`](docs/INSTALL.md) for the full procedure and [`docs/INSTALL-LINUX-DETAILS.md`](docs/INSTALL-LINUX-DETAILS.md) for keys, Claude Code, the .deb and GTK3 build.
See [`docs/KIKO-AND-CLI.md`](docs/KIKO-AND-CLI.md) (and `.bg.md`) for Claude Code, aider, goose, rex, OpenCode, Codex and Gemini through the gateway.
See [`docs/clients/CODEX.md`](docs/clients/CODEX.md) for Codex CLI through kiko on Windows (config.toml, sandbox, PowerShell).
See [`docs/clients/README.md`](docs/clients/README.md) for the index of tested CLI clients (Claude Code, Codex, Aider, Goose, Gemini CLI).

## Upstream format policy

kiko talks **only the OpenAI chat-completions format** to upstream providers; the client fronts (Anthropic
`/v1/messages` for Claude Code, `/v1/chat/completions`, `/v1/responses`, the Gemini-CLI front) stay. Gemini goes
through its OpenAI-compatible endpoint. The **native Gemini API was removed in 0.4.0**;
the last version with it is **0.3.0** (last tag before the change: `backup-before-depath-20261126`). The future
C/OpenWrt kiko supports only the OpenAI format. Details: [`CHANGELOG.md`](CHANGELOG.md) and
[`docs/design/2026-11-28-openai-only-upstream.md`](docs/design/2026-11-28-openai-only-upstream.md).

## What is in 0.4.0

Supported:

- **Gateway:** `gateway/kiko_lite` (the proxy, Python 3.12+, standard library only) with `kiko_runtime_lib`
  (the `kiko-lite` command and its supervisor).
- **kikolib 0.3.2** (`gateway/kikolib`, a separate PyPI package, Python 3.11+, standard library only). Its next
  minor release, 0.4.0, will come with a native Rust version of some components, usable on Linux and FreeBSD
  through the native variant.
- **Windows tray** (`tray/win`, native C on the shared core `tray/common`). The Windows installer also offers two
  Python variants of it: `tray/tk` (Tk 9, standard library only) and `tray/python` (pystray + Pillow); both share
  their behaviour code in `tray/wincore`.
- **GTK3 tray** (`tray/gtk3`, Linux Mint / Cinnamon; also built as a `.deb`).
- Install and packaging: `tools/win` (Windows portable install), `packaging/build-deb.sh`.

Not maintained (written, never built or proven on a real machine, no CI build or no tests): the Qt6 tray
(`tray/qt6`), the macOS tray (`tray/mac`) and the TQt3 applet (`tray/tqt3`).

Experimental: the Rust kernel (`rust/`, built and gated on a home
Linux box, used by nothing in the gateway yet) and the embedded C proxy `embedded/` (libkiko library with unit
tests; the `kiko-wrt` daemon does not build yet).

## Components

| Folder | What |
|---|---|
| `gateway/` | AI proxy (`kiko_lite` + `kikolib`) - Python, stdlib only |
| `web/` | Admin web UI - Python, stdlib only (not shipped in a package yet) |
| `spy/` | Live log viewer - Python, stdlib only (not shipped in a package yet) |
| `tray/` | System tray front-ends (see below) |
| `rust/` | kiko-kernel, a Rust shared library with a C ABI - experimental, see [rust/](rust/README.md) |
| `embedded/` | libkiko (C library) and kiko-wrt (C11 proxy for OpenWrt) - experimental, see [embedded/](embedded/README.md) |

## Tray

| Folder | Status | What |
|---|---|---|
| `tray/common/` | supported | Shared C11 core (state machine, HTTP, icon) |
| `tray/win/` | supported | Windows - Win32 + Shell_NotifyIconW (the reference) |
| `tray/gtk3/` | supported | Linux Mint/Cinnamon - GTK3 |
| `tray/tk/` | supported (Windows, `tray-tk`) | Windows tray variant: Tk 9, stdlib only |
| `tray/wincore/` | supported (Windows) | Shared behaviour code of the two Python Windows trays (`tray/tk`, `tray/python`) |
| `tray/python/` | supported (Windows, `tray-py`) | Windows tray variant: pystray + Pillow (private venv) |
| `tray/qt6/` | not maintained | KDE Plasma - Qt6, never built |
| `tray/mac/` | not maintained | macOS - NSStatusItem, never built |
| `tray/tqt3/` | not maintained | Q4OS/Trinity - TQt3 applet, never built |

## Folder index

Every folder has a `README.md` (what is here, how to build / test, what green looks like) and a `STATUS.md` (state,
open items, last checked). Folders that are packaged or hash-checked keep these as sidecar files next to them
(for example `gateway/kiko_lite.STATUS.md`, `tray/tools.README.md`, `rust/lib-kit.STATUS.md`).

| Folder | One line |
|---|---|
| `.github/workflows/` | CI workflows (tests, Windows tray, PyPI publishing, kernel gates); notes in `docs/CI-WORKFLOWS.md` (kit path: no files added there) |
| `docs/` | Install, build, API contract, design notes, research; user guides of the trays in `docs/tray/` |
| `gateway/` | The proxy `kiko_lite`, `kikolib`, `kiko_runtime_lib`, demos and the gateway tests |
| `web/` | Admin web UI (stdlib Python) |
| `spy/` | Live log viewer (stdlib Python) |
| `tray/` | Tray apps: shared C core `common/`, `win/`, `gtk3/`, `tk/`, `python/`, `wincore/`, experimental `qt6/`, `mac/`, `tqt3/` |
| `tools/` | Test runner, header check, Windows portable installer and their tests |
| `packaging/` | `.deb` build scripts and the `pkgkit` packaging kit |
| `rust/` | Rust kernel with a C ABI (experimental, kit-checked) |
| `embedded/` | libkiko and the OpenWrt proxy (experimental) |

## Testing

All tests: `python tools/run_tests.py` (writes `test-results.txt`). Prerequisites, per-suite commands and the manual
test plans are in [`TESTING.md`](TESTING.md).

## AI authorship

Code here is largely written by AI models under the author's direction.

- Each source file's `AI models:` header line lists the models that wrote or edited it.
- Each AI-written commit carries a trailer `AI-Models: <ids>`.
- Unknown history is marked as such (`AI models: unknown (before 2026-11-24)`).
- `python -I tools/check_ai_header.py` fails if a file with an `Author:` header has no `AI models:` line.

## License

MIT — Copyright Peter Kokosharov <peter.kokosharov@gmail.com>
