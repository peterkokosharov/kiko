<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# Codex CLI through kiko

## What and why

Codex is OpenAI's coding agent for the terminal. It reads files, runs shell commands and edits code. Pointed at
kiko it uses kiko's models (for example `haiku`) instead of an OpenAI account: no OpenAI login, no ChatGPT plan, no
Codex trial. Current Codex speaks only `wire_api = "responses"`; kiko serves `POST /v1/responses` (streaming and
tool calls work), so a custom provider is enough.

Verified 2026-11-30: Codex CLI 0.172.0 (portable Windows build) + kiko on `127.0.0.1:4000` + model `haiku`:
wrote and ran a Python hello world, and wrote, compiled (g++) and ran a C++ one.

## Install (portable) and remove

Download the standalone Windows x86_64 build from the openai/codex GitHub release (`codex.exe`,
`codex-command-runner.exe`, `codex-windows-sandbox-setup.exe`) into one folder, for example
`C:\private\tools\codex`. Keep all state in a `home` subfolder and always start with `CODEX_HOME` set to it. Nothing
goes to the registry or AppData. Never run `codex login`.
Remove: delete the folder. Nothing else was installed.

## config.toml (`%CODEX_HOME%\config.toml`, no secrets)

```toml
model = "haiku"
model_provider = "kiko"
approval_policy = "never"
sandbox_mode = "workspace-write"

[windows]
sandbox = "unelevated"

[model_providers.kiko]
name = "kiko gateway"
base_url = "http://127.0.0.1:4000/v1"   # use your kiko port
env_key = "KIKO_API_KEY"
wire_api = "responses"
```

## Environment

`KIKO_API_KEY` must be set to any non-empty value (for example `kiko`); kiko on localhost does not check it. If
kiko is ever bound beyond localhost, use a real key and keep it out of the file. Example (Git Bash):

```
CODEX_HOME=/c/private/tools/codex/home KIKO_API_KEY=kiko codex.exe exec --skip-git-repo-check \
  -c model_provider=kiko -m haiku "<prompt>" </dev/null
```

Codex prints "Model metadata for `haiku` not found": harmless, it falls back to default metadata.

## Windows notes

- Sandbox: without `[windows] sandbox = "unelevated"` Codex fell back to read-only and rejected every command.
  "unelevated" needs no admin rights. It is process-level (restricted token and ACLs), not a container or VM; network is
  not isolated. A guard against accidents, not against a hostile model. Writing outside the workdir was not attack-tested.
- Shell: Codex runs commands in PowerShell 5.1: no `&&` (use `;`), and `echo x > file` writes UTF-16 with BOM
  (use `Set-Content -Encoding utf8`). Haiku coped on its own; for weaker models put a hint in `AGENTS.md`.
- C++: no compiler is installed system-wide. Use portable w64devkit (GCC) and put its `bin` first on PATH in the
  launcher script only, for example `C:\Users\<you>\tools\w64devkit-2.11.0\bin`. Haiku then compiled with plain `g++`.
- Models: free API-key models are not in kiko on purpose; each developer adds his own keys. Models
  without a working `/v1/responses` (some NVIDIA NIM ones) cannot be used with Codex at all.

## The tray menu

There is no Codex item in the tray. An earlier greyed placeholder "Codex (coming)" did nothing and was removed
(2026-11-30). Codex is started from a terminal as above. Older notes on Codex in kiko
(`KIKO-AND-CLI.md`, Linux launcher `codex-in-kiko`; `gateway/HOME-TEST.md`, which lacks `/v1` and `wire_api`)
are superseded by this page for Windows.

Sources:
- C:\private\tools\codex\FINDINGS.md and README.md (local test notes, 2026-11-30).
- kiko tray source `tray/common/kt_presenter.c`, menu code (repo state 2026-11-30).
- docs/KIKO-AND-CLI.md, Codex section (repo, Linux setup, 2026-11-29).
