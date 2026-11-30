<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# Goose through kiko

## What and why

Goose is an open-source agent (originally from Block, Rust binary) with a built-in developer extension: it writes
files and runs shell commands by itself, using function calls. Its `openai` provider accepts a custom host and path,
so kiko's chat-completions endpoint is enough. No account with any model vendor is needed.

Verified 2026-11-30: Goose 1.61.1 (portable `goose.exe`) + kiko + model `haiku`.
- Test A (`goose run --no-session -i promptA.txt`, stdin /dev/null): answered "Здравей! 👋". Pass.
- Test B (fresh folder): Goose called its `write` tool (`hello.py`), then `shell` (`python hello.py`) and showed
  `Hello, world!`. Pass. Tool calls work through kiko.

## Install (portable) and remove

Unpack `goose.exe` into `tools\goose-1.61.1`. All state lives in `tools\goose-1.61.1\root` because the wrappers set
`GOOSE_PATH_ROOT`; `GOOSE_DISABLE_KEYRING=1` keeps secrets out of the Windows credential store.
Remove: delete `tools\goose-1.61.1` and `tools\goose.cmd`.

## Setup (no secrets): `tools\goose-1.61.1\run-kiko.cmd`

```
set "GOOSE_PATH_ROOT=%~dp0root"
set "GOOSE_DISABLE_KEYRING=1"
set "GOOSE_PROVIDER=openai"
set "GOOSE_MODEL=haiku"
set "GOOSE_MODE=auto"
set "OPENAI_HOST=http://127.0.0.1:4000"
set "OPENAI_BASE_PATH=v1/chat/completions"
if not defined OPENAI_API_KEY set "OPENAI_API_KEY=kiko-local"
```

No `goose configure` is needed (that would write a config file). `OPENAI_API_KEY` is any non-empty value on
localhost. `GOOSE_MODE=auto` lets the agent run tools without asking: use it only in a throw-away folder.
The wrapper also puts w64devkit (`g++`) first on PATH for C++ tasks.

## Quirks

- `--text "..."` with spaces or Cyrillic is split by `cmd //c "..."` ("unexpected argument"): use `-i file`.
- The first line of a run shows the model as `openai haiku`; Goose has no model metadata for `haiku` (harmless).

## What does NOT work / not tested

- Not tested: MCP extensions beyond the built-in developer one, recipes, the desktop app, long sessions.
- No OS sandbox: in `auto` mode the shell runs with your rights.

## What the vendor ties you to by default

Goose is Apache-2.0 and provider-neutral, but first start (`goose configure`) steers you to pick a hosted provider,
and it has an anonymous telemetry setting. From memory, not re-verified. With the env above nothing is asked.

Sources:
- `goose.exe run --help` of the installed 1.61.1, 2026-11-30.
- Goose docs, provider "openai" variables `OPENAI_HOST`, `OPENAI_BASE_PATH` (from memory; confirmed by the working run), 2026-11-30.
- Test output in C:\private\clients-test\goose\testA.out and testB.out, 2026-11-30.
