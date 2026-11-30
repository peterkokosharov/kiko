<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# Aider through kiko

## What and why

Aider is a terminal pair-programming tool: you add files to a chat, the model returns edits, Aider applies them
(and commits them if the folder is a git repo). It talks to models through LiteLLM, so any OpenAI-compatible endpoint
works: prefix the model with `openai/` and set the base URL. Through kiko you need no OpenAI/Anthropic account.

Verified 2026-11-30: Aider 0.86.2 (portable, own Python 3.12) + kiko + model `haiku` ("whole" edit format).
- Test A (stdin from /dev/null, `--message`): answered "Здравей! С какво мога да помогна?". Pass.
- Test B (fresh folder): created `hello.py` with `print("Hello, World!")`; Aider's own `--test-cmd` + `--auto-test`
  ran it and printed `Hello, World!`. Pass. Aider itself never runs code it wrote unless you give it a test command
  or use `/run`.

## Install (portable) and remove

Aider is installed with `uv` into a private venv (`tools\aider-0.86.2\venv`). History, cache and analytics log are
kept in `tools\aider-0.86.2\data` by the wrapper `tools\aider.cmd` (env vars `AIDER_*`, `XDG_CACHE_HOME`).
Remove: delete `tools\aider-0.86.2` and `tools\aider.cmd`. Nothing is in the registry or AppData.

## Setup (no secrets): `tools\aider-0.86.2\run-kiko.cmd`

```
set "OPENAI_API_BASE=http://127.0.0.1:4000/v1"
if not defined OPENAI_API_KEY set "OPENAI_API_KEY=kiko-local"
call ..\aider.cmd --model openai/haiku --no-show-model-warnings --no-auto-commits --no-gitignore ^
     --no-check-update --no-pretty --no-stream %*
```

`OPENAI_API_KEY` may be any non-empty value while kiko listens on localhost only. Example (Git Bash, from the
project folder): `cmd //c "...\run-kiko.cmd --yes-always --message-file ..\prompt.txt" </dev/null`.

## Quirks

- Put the prompt in a file (`--message-file`): passing text with spaces or Cyrillic through `cmd //c "..."` splits
  it into several arguments ("unrecognized arguments").
- Words of a `--message` can be taken as file names ("Added Кажи to the chat"); harmless.
- A `--test-cmd` with spaces and quotes gets mangled the same way: point it at a small `.cmd` file.
- Without a tty Aider prints "Can't initialize prompt toolkit" and falls back to plain input; harmless.
- Model metadata for `haiku` is unknown to LiteLLM: no cost line, default limits. `--no-show-model-warnings` hides it.

## What does NOT work / not tested

- No tool calling: Aider asks for edits as text, so it does not need function calls from the model.
- Not tested: repo map on a large project, `--watch-files`, voice, the browser GUI.
- Streaming is switched off in the wrapper (`--no-stream`) for clean logs; kiko streaming was not tested here.

## What the vendor ties you to by default

Aider is open source (Apache-2.0, Aider-AI), no company account is needed. Defaults to check, from memory (not
re-verified): it looks for provider keys of OpenAI/Anthropic/OpenRouter, can open an OpenRouter OAuth page, checks for
new versions and has opt-in anonymous analytics (the wrapper sets `AIDER_ANALYTICS_DISABLE` and `AIDER_CHECK_UPDATE`).

## Remove

Delete `tools\aider-0.86.2`, `tools\aider.cmd`. The test folder `C:\private\clients-test\aider` can go too.

Sources:
- `aider --help` of the installed 0.86.2 (options `--openai-api-base`, `--model`, `--message-file`, `--test-cmd`), 2026-11-30.
- Aider docs, "OpenAI compatible APIs": https://aider.chat/docs/llms/openai-compat.html (from memory, not fetched, 2026-11-30).
- Test output in C:\private\clients-test\aider\testA.out and testB.out, 2026-11-30.
