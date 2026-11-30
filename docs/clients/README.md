<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# CLI clients through kiko

kiko is an OpenAI-format gateway (`/v1/chat/completions`, `/v1/responses`) that also speaks Anthropic
(`/v1/messages`) and Gemini-native (`:generateContent`, translated by kiko). Any client that can change its base URL
can use it. Tested 2026-11-30 on Windows 11 + Git Bash, model `haiku`, kiko on `127.0.0.1:4000`.

| Client | Version tested | Status | Page |
|---|---|---|---|
| Claude Code | (see KIKO-AND-CLI.md) | works (Anthropic format) | [../KIKO-AND-CLI.md](../KIKO-AND-CLI.md) |
| Codex CLI | 0.172.0 | works (`/v1/responses`) | [CODEX.md](CODEX.md) |
| Aider | 0.86.2 | works (chat completions, via LiteLLM) | [AIDER.md](AIDER.md) |
| Goose | 1.61.1 | works (chat completions, `openai` provider) | [GOOSE.md](GOOSE.md) |
| Gemini CLI | 0.71.1 | works; no adapter needed, kiko translates Gemini-native | [GEMINI.md](GEMINI.md) |
| OpenCode | 2.2.6 | works (chat completions, openai-compatible provider); needs deny rules, see page | [OPENCODE.md](OPENCODE.md) |

All five newer ones passed the same two checks: A) a non-interactive greeting, B) write, run and show a Python hello
world in a fresh folder.

Recommended client: **rex**, the owner's own (stdlib only, speaks kiko natively, no vendor lock-in). The others are
a matter of taste and company policy: each is made by a vendor or foundation with its own defaults (accounts,
telemetry, update checks); the pages list them. Always keep the client's state inside its own folder and the API
key out of files.

Sources:
- Test runs in C:\private\clients-test\ (aider, goose, gemini), 2026-11-30.
- docs/KIKO-AND-CLI.md and docs/gateway/DEV.md (repo, 2026-11-30).
