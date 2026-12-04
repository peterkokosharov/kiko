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
bash packaging/build-deb.sh           # gateway -> kiko_0.3.0_all.deb
bash packaging/build-tray-gtk3-deb.sh # GTK3 tray -> kiko-tray-gtk3_0.1.0_amd64.deb
sudo apt install -y ./dist/kiko_0.3.0_all.deb ./dist/kiko-tray-gtk3_0.1.0_amd64.deb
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
through its OpenAI-compatible endpoint. The **native Gemini API was removed in the next version (planned 0.4.0)**;
the last version with it is **0.3.0** (last tag before the change: `backup-before-depath-20261126`). The future
C/OpenWrt kiko supports only the OpenAI format. Details: [`CHANGELOG.md`](CHANGELOG.md) and
[`docs/design/2026-11-28-openai-only-upstream.md`](docs/design/2026-11-28-openai-only-upstream.md).

## Components

| Folder | What |
|---|---|
| `gateway/` | AI proxy (`kiko_lite` + `kikolib`) — Python, stdlib only |
| `web/` | Admin web UI — Python, stdlib only |
| `spy/` | Live log viewer — Python, stdlib only |
| `tray/` | System tray front-end (see below) |
| `embedded/` | kiko-wrt, a C11 proxy for OpenWrt built on libkiko (plan only), see [embedded/](embedded/README.md) |

## Tray

| Folder | What |
|---|---|
| `tray/python/` | pystray + Pillow tray (private venv on Windows: `tray-py`) |
| `tray/tk/` | Tk 9 tray, stdlib only (Windows: `tray-tk`); shared logic in `tray/wincore/` |
| `tray/common/` | Shared C11 core (state machine, HTTP, icon) |
| `tray/win/` | Windows — Win32 + Shell_NotifyIconW |
| `tray/gtk3/` | Linux Mint/Cinnamon — GTK3 |
| `tray/qt6/` | KDE Plasma — Qt6 |
| `tray/tqt3/` | Q4OS/Trinity — TQt3 |
| `tray/tk/` | Any platform — Python tkinter, stdlib only |
| `tray/mac/` | macOS — NSStatusItem |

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
