# OpenCode CLI Local Proxy — Design Document

Date: 2026-11-28  
Status: Draft  
Author: iceman-free

## 1. Goal

Create a local OpenAI-compatible proxy server that wraps the `opencode` CLI, allowing any OpenAI-compatible client (kiko, ai-rex, Layka, Turbo Vision TUI, etc.) to use opencode's models (free models, kiko-proxied models, and opencode-authenticated providers) through a standard `/v1/chat/completions` endpoint.

This mirrors the existing `claude_cli_gateway.py` pattern but targets `opencode run` instead of `claude -p`.

## 2. Motivation

- OpenCode has access to models that are not available elsewhere (free models: `opencode/deepseek-v4.1-flash-free`, `opencode/nemotron-3.5-super-vl-free`, etc., plus kiko-proxied models).
- OpenCode CLI supports `--format json` for structured output.
- There is no OpenAI-compatible proxy in front of opencode — `opencode serve` is a web UI server with auth, not a standard API.
- Kiko cannot natively shell out to `opencode run` — it only supports HTTP-based providers.
- A gateway would let kiko, ai-rex, and all apps use opencode models transparently.

## 3. Architecture

```
┌─────────────┐     ┌──────────────────────┐     ┌──────────────┐
│  App/Client  │────▶│  opencode gateway    │────▶│  opencode run│
│  (ai-rex,   │     │  (port 4002)         │     │  --format    │
│   kiko,      │     │  OpenAI-compatible   │     │  json        │
│   Layka)     │     │  /v1/chat/completions│     │              │
└─────────────┘     └──────────────────────┘     └──────────────┘
                            │
                            ▼
                    ┌──────────────┐
                    │  opencode    │
                    │  (models:    │
                    │  kiko/*,     │
                    │  opencode/*) │
                    └──────────────┘
```

### Chain with kiko

```
App → kiko (port 4000) → opencode gateway (port 4002) → opencode run → model
```

Or directly:

```
App → opencode gateway (port 4002) → opencode run → model
```

## 4. Design

### 4.1 Gateway Server

**File:** `scripts/opencode_cli_gateway.py` (new, in rex repo)  
**Language:** Python stdlib only  
**Port:** 4002 (default, configurable via `--port`)  
**Bind:** `127.0.0.1` only (security: no remote access)

### 4.2 Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/v1/models` | GET | List available opencode models |
| `/v1/chat/completions` | POST | OpenAI-compatible chat completion |
| `/health` | GET | Health check |

### 4.3 Request Flow

1. Client sends `POST /v1/chat/completions` with `{"model": "opencode/nemotron-3.5-super-vl-free", "messages": [...]}`
2. Gateway translates messages into a prompt string
3. Gateway runs `opencode run --model <model> --format json "prompt"` as subprocess
4. Gateway parses JSON output from opencode
5. Gateway returns OpenAI-compatible response: `{"choices": [{"message": {"role": "assistant", "content": "..."}}]}`

### 4.4 Tool Calling

OpenCode's `--format json` output may include tool calls. The gateway should:
- Parse tool calls from opencode's JSON output
- Return them as OpenAI `tool_calls` with `finish_reason: "tool_calls"`
- Client runs the tools and sends results back as `role: tool` messages
- Gateway includes tool results in the next prompt

### 4.5 Model Listing

`GET /v1/models` should return opencode's available models:
- Run `opencode models` to get the list
- Cache for 60 seconds
- Return in OpenAI format: `{"object": "list", "data": [{"id": "...", "object": "model", ...}]}`

### 4.6 Concurrency

- Max 4 concurrent `opencode run` processes (like claude_cli_gateway)
- Additional requests queue, then get 503 if timeout
- Each process runs in a private temp directory (cleaned up after)

### 4.7 Authentication

- No API key needed (opencode uses its own auth)
- Optional token via `--token-file` or `AI_REX_GATEWAY_TOKEN` env var
- Host header check (DNS rebinding protection)
- `Content-Type: application/json` required

### 4.8 Streaming

- `stream: true` → SSE after opencode finishes (one content chunk + stop chunk + [DONE])
- OpenCode's `--format json` is not streaming, so this is batch-then-stream

## 5. Configuration

### kiko provider entry (in kiko-config.yaml or opencode.json)

```yaml
# In kiko (if kiko supports openai provider with custom base_url):
- model_name: opencode-nemotron
  litellm_params:
    model: openai/opencode/nemotron-3.5-super-vl-free
    api_base: http://127.0.0.1:4002/v1
    api_key: dummy
```

### rex config (rex.config)

```ini
[backend.opencode]
provider = openai
base_url = http://127.0.0.1:4002/v1
model = opencode/nemotron-3.5-super-vl-free
# no api_key_env needed
```

### ai-rex wrapper

```bash
export AI_REX_LITELLM__BASE_URL=http://127.0.0.1:4002  # point to opencode gateway
```

## 6. Implementation Plan

### Phase 1: Basic Gateway (MVP)
1. Create `scripts/opencode_cli_gateway.py`
2. Implement `/health` and `/v1/models` (from `opencode models`)
3. Implement `/v1/chat/completions` (non-streaming, text only)
4. Test with `curl` and `ai-rex`

### Phase 2: Tool Calling
5. Parse tool calls from opencode JSON output
6. Return as OpenAI `tool_calls`
7. Handle tool results in follow-up requests

### Phase 3: Streaming
8. Implement SSE streaming (batch-then-stream)
9. Test with ai-rex `--no-stream` and streaming

### Phase 4: Integration
10. Add opencode provider to kiko config
11. Test end-to-end: app → kiko → opencode gateway → opencode run
12. Document in README and CONNECTING-MODELS.md

## 7. Differences from claude_cli_gateway.py

| Feature | claude_cli_gateway | opencode_cli_gateway |
|---|---|---|
| Backend command | `claude -p` | `opencode run --format json` |
| Tool emulation | Gateway parses XML/JSON envelope from claude output | OpenCode has native tool support; parse from JSON output |
| Auth | Claude CLI login (subscription) | OpenCode's own auth (kiko, opencode free models) |
| Models | haiku, sonnet, opus | All opencode models (kiko/*, opencode/*) |
| Concurrency | 4 (configurable) | 4 (configurable) |
| Streaming | SSE after CLI finishes | SSE after opencode finishes |
| Port | 4000 (default) | 4002 (default, to avoid conflict with kiko) |

## 8. Open Questions

1. **OpenCode output format**: Does `opencode run --format json` produce a clean JSON response with `content` and `tool_calls` fields? Need to test.
2. **Tool calling**: Does opencode's JSON output include tool calls in a parseable format? Need to investigate.
3. **Session management**: Should the gateway maintain opencode sessions (`--session`) for multi-turn conversations, or treat each request as independent?
4. **Model names**: OpenCode uses `provider/model` format (e.g., `kiko/nemotron-ultra`). Should the gateway expose these as-is or normalize?
5. **Rate limiting**: OpenCode free models may have rate limits. Should the gateway implement cooldowns?
6. **Authentication**: OpenCode serve requires auth. Does `opencode run` also require auth, or does it use stored credentials?

## 9. Risks

- **OpenCode CLI may change output format** between versions — gateway needs to handle format changes gracefully.
- **Process spawning overhead** — each request spawns a new `opencode run` process. Could be slow for simple queries.
- **Tool calling complexity** — if opencode's JSON output doesn't cleanly separate tool calls from text, parsing becomes fragile.
- **Rate limits** — free opencode models may have strict rate limits that the gateway needs to handle.

## 10. Next Steps

1. Test `opencode run --format json` output format manually
2. Create `scripts/opencode_cli_gateway.py` (Phase 1)
3. Test with curl
4. Integrate with kiko and ai-rex
5. Document in README and CONNECTING-MODELS.md