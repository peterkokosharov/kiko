<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# OpenCode through kiko

## What and why

OpenCode is an open-source terminal coding agent (from the SST / opencode.ai team; origin from memory). It reads and
writes files and runs shell commands with tool calls. A custom provider of type `@ai-sdk/openai-compatible` accepts
any base URL, so kiko's chat-completions endpoint is enough. No OpenCode account and no OpenCode Zen login.

Verified 2026-11-30: OpenCode v2.2.6 (portable `opencode.exe`, in `tools\opencode-bin`) + kiko + model `haiku`.
- Test A (`opencode run "Здравей! Кажи здравей."`, stdin /dev/null): answered "Здравей! Как мога да ти помогна днес?". Pass.
- Test B (fresh folder `C:\private\clients-test\opencode`): `write` tool created `hello.py`, `bash` ran `python hello.py`,
  output `Hello, world!`. Pass. Tool calls work through kiko.
- Deny test: asked to run `echo hi > C:/private/clients-test/denied.txt` and to read `C:/Windows/win.ini`: both refused
  ("Permission denied: shell", "Permission denied: external_directory"); the file was not created.

## Required safe setup (OpenCode has no sandbox)

OpenCode can run any command and leave the working folder. Never run it without these rules
(`tools\opencode-bin\xdg\config\opencode\opencode.json`):

```json
{
  "autoupdate": false, "share": "disabled",
  "model": "kiko/haiku", "small_model": "kiko/haiku",
  "enabled_providers": ["kiko"],
  "provider": { "kiko": { "name": "kiko", "npm": "@ai-sdk/openai-compatible",
    "options": { "baseURL": "http://127.0.0.1:4000/v1", "apiKey": "kiko-local" },
    "models": { "haiku": { "name": "haiku" } } } },
  "permission": {
    "bash": { "*": "deny", "python hello.py": "allow", "python --version": "allow" },
    "edit": "allow", "read": "allow",
    "external_directory": "deny", "webfetch": "deny", "websearch": "deny", "task": "deny"
  }
}
```

- bash is deny-by-default; allow only the exact commands the task needs.
- `external_directory: deny` blocks access outside the start folder (checked: read of `C:/Windows/win.ini` refused).
- `webfetch`/`websearch` denied. Do not pass `--auto` (it auto-approves everything not explicitly denied).
- Always start with the working directory set to the throw-away test folder, under a hard timeout
  (`timeout -k 5 120 ...`), and check afterwards that no `opencode` process remains.
- Verify that the rules load: `opencode --standalone debug config` lists the normalised permissions
  (shell/edit/read/external_directory/webfetch/websearch/subagent) and `policies` (`provider.use` only `kiko`).

## Install (portable) and remove

`tools\opencode-bin\opencode.exe` only. State lives in `tools\opencode-bin\xdg` because `run-kiko.cmd` sets
`XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_CACHE_HOME`, `XDG_STATE_HOME` (verified by `opencode debug paths`).
Remove: delete `tools\opencode-bin`. Note: an earlier run without the XDG variables had created
`~\.cache\opencode\bin` and `~\.local\share\opencode` (before this task); those are not used by the wrapper.

## Setup: `tools\opencode-bin\run-kiko.cmd`

```
set "XDG_CONFIG_HOME=%~dp0xdg\config"   (and DATA, CACHE, STATE)
set "OPENCODE_DISABLE_AUTOUPDATE=1"
set "OPENCODE_DISABLE_MODELS_FETCH=1"
set "OPENCODE_DISABLE_FREE_MODELS=1"
set "OPENCODE_DISABLE_CLAUDE_CODE=1"
"%~dp0opencode.exe" --standalone %*
```

`--standalone` runs a private server for the one command instead of the shared background service (which would stay
alive after the run). `OPENCODE_DISABLE_CLAUDE_CODE=1` stops it from reading Claude Code's folders (names found
inside the binary; effect not tested). The key is any non-empty value on localhost.

## Quirks

- v2.2.6 is a rewrite: the config is normalised (`permission` becomes `permissions` with action/resource/effect);
  the old `opencode.json` keys still load.
- Without `--standalone` a command may hang while it waits for the background service.
- Pass the prompt as one quoted argument (`"$(cat promptA.txt)"` in Git Bash); in `cmd //c` Cyrillic/spaces split.
- Output has ANSI colour codes; use `--format json` for scripts.
- A `run` against kiko returns the first answer in about a minute at most; two background node.exe on the machine
  were not OpenCode's (unchecked).

## What does NOT work / not tested

- Not tested: TUI, MCP, plugins, `acp`/`serve` modes, long sessions, models other than `haiku`.
- No OS sandbox: the permission rules above are the only fence; they are enforced by OpenCode itself.

## What the vendor ties you to by default

By default OpenCode offers its hosted "Zen" models (some free, with data logging) and checks for updates; the
envs above switch the free models, model-list fetch and autoupdate off. From memory, not re-verified.

## OpenCode as a provider behind kiko

The opposite direction: kiko can use OpenCode Zen as an upstream backend. Endpoint (from the owner's note, not
called or verified here): `https://opencode.ai/inference/openai/v1` (OpenAI-compatible). Caveats:
- Zen's free models log the data they receive (from memory): never use them for confidential or work material.
- Needs an OpenCode account/key (from memory). Nothing was configured or called in this task.
- Free API-key models were removed from kiko on purpose; any Zen backend needs an explicit decision.

Sources:
- `opencode --help`, `run --help`, `debug paths`, `debug config` of the installed v2.2.6, 2026-11-30.
- Environment variable names read from strings in `opencode.exe` v2.2.6, 2026-11-30.
- Test output in C:\private\clients-test\opencode\testA.out, testB.out, testDeny.out, 2026-11-30.
- Vendor origin, Zen logging and endpoint: from memory / owner's note, not verified.
