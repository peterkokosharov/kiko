<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# Gemini CLI through kiko

## What and why

Gemini CLI is Google's terminal agent (Node.js). It speaks only Google's native Gemini API
(`generateContent` / `streamGenerateContent`, function calls as `functionCall` / `functionResponse` parts). It can be
redirected: the `@google/genai` SDK and the CLI read `GOOGLE_GEMINI_BASE_URL` (bundle of 0.71.1 has a "gateway" auth
type for it). Verdict: **no adapter has to be written.** kiko's gateway already serves
`POST /v1beta/models/<m>:generateContent` and `:streamGenerateContent`. The translation to the Anthropic Messages
body and back is done by kiko itself (`gateway/kiko_lite/gemini_front.py`); no third-party adapter is involved.

Verified 2026-11-30: Gemini CLI 0.71.1 + portable Node 26.13.1 + kiko + model `haiku`. No Google login.
- Test A (`-p .` with the prompt on stdin): answered "Здравей! 👋". Pass.
- Test B (`--approval-mode yolo`, fresh folder): created `hello.py`, ran it, showed `Hello, World!`. Pass (tool
  calls translated both ways).
- Direct probe: `curl -X POST .../v1beta/models/haiku:generateContent` returned a Gemini-shaped `candidates` answer.

## Setup (no secrets)

Wrapper `tools\gemini-cli-0.71.1\run-kiko.cmd`:

```
set "GOOGLE_GEMINI_BASE_URL=http://127.0.0.1:4000"
if not defined GEMINI_API_KEY set "GEMINI_API_KEY=kiko-local"
set "GEMINI_CLI_TRUST_WORKSPACE=true"
set "GEMINI_TELEMETRY_ENABLED=false"
call ..\gemini.cmd --model haiku %*
```

State is in `tools\gemini-cli-0.71.1\home` (`GEMINI_CLI_HOME`). Its `.gemini\settings.json`:

```json
{ "security": { "auth": { "selectedType": "gemini-api-key" } },
  "general": { "disableAutoUpdate": true },
  "privacy": { "usageStatisticsEnabled": false }, "telemetry": { "enabled": false } }
```

Run (Git Bash): `cmd //c "...\run-kiko.cmd --approval-mode yolo -p ." < prompt.txt` (stdin is the prompt).

## How the Gemini routes work

kiko-lite serves `POST /v1beta/models/{m}:generateContent` and `:streamGenerateContent?alt=sse` (key from header
`x-goog-api-key`). `gateway/kiko_lite/gemini_front.py` converts the Gemini body (`contents`, `systemInstruction`,
`tools.functionDeclarations`, `generationConfig`, `toolConfig`) to the Anthropic Messages body, runs the usual kiko
pipeline (resolver, failover, cooldowns, billing, log) and converts the result back, streaming included. There is no
`:countTokens` route.

## Quirks

- 0.71.1: `selectedType: "gateway"` is rejected ("Invalid auth method selected", exit 41); `gemini-api-key` works and
  the base URL is still honoured.
- Headless run in a new folder stops with exit 55 (untrusted directory) unless `GEMINI_CLI_TRUST_WORKSPACE=true`.
- Warnings "True color not detected" and "Ripgrep is not available" are harmless.
- `-m haiku` is an unknown model name to the CLI; it passes it through.

## What the vendor ties you to by default

Default login is "Login with Google" (OAuth, Google account, Code Assist quota); alternatives are an AI Studio key or
Vertex AI. Telemetry and usage statistics are on unless switched off (settings above). Apache-2.0 code. From memory,
not re-verified. Through kiko none of this is used.

## Remove

Delete `tools\gemini-cli-0.71.1`, `tools\node-26.13.1` (if nothing else uses it) and `tools\gemini.cmd`.

Sources:
- Gemini CLI 0.71.1 bundle (`node_modules/@google/gemini-cli/bundle`: `GOOGLE_GEMINI_BASE_URL`, `getAuthTypeFromEnv`, `validateAuthMethod`), read 2026-11-30.
- Test output in C:\private\clients-test\gemini\testA.out and testB.out, 2026-11-30.
