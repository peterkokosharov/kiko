# Phase 0 findings (owner)

Status: PARTIAL (auto-collected from local `~/.kiko/kiko.db` on 2026-12-05; no secrets copied). Real router/OpenWRT measurements still TODO.

## Environment
- Date: 2026-12-05
- Source: local kiko DB `~/.kiko/kiko.db` (read-only query)
- DB responses range: 2026-11-24 18:33:11 .. 2026-12-03 12:08:58
- Real kiko version/commit: TODO
- OpenWRT version / target: TODO
- Config summary (sanitized): providers = gemini, nvidia, openai, groq, dashscope, mistral, openrouter (OpenAI-compatible/Gemini-style upstream bases; key env names only)

## Real usage (from logs/metrics)
- Responses recorded: 2486
- Streaming: 1716 stream=true, 770 non-stream/null (stream is common)
- Tools/function calling: 1709 requests with `tools`, 867 with `tool_choice` (tools are common)
- Output errors recorded: 97
- Top models (by requests): nemotron-ultra 1438, llama-nemotron 679, sonnet 125, gemini-lite 105, opus 56, ministral-3b 24, nvidia-large 20, codestral 18, nemotron-super 11, nemotron-3.5-super-vl-120b-a12b 7, gpt-astra 2, muse-glimmer 1
- Request/response sizes (chars, JSON): avg input 582751, max input 2381406, avg output 3202, max output 48336 (inputs can be very large)
- Request shape sample (stream): keys include `model,messages,system,tools,metadata,max_tokens,thinking,context_management,output_config,stream`
- Request shape sample (non-stream): keys include `model,max_tokens,system,messages,stop_sequences,metadata`
- Response shape sample: keys include `id,type,role,model,content,stop_reason,usage` (object field not always present)
- Tool schema sample: tool objects include `name,description,input_schema`

## Quirks / compatibility notes
- Clients quirks: TODO (capture real client wire traces)
- Upstream quirks: mixed providers/models; OpenAI-compatible and Gemini provider configured.
- Error/retry cases seen: 97 output errors in history (details need sanitized extraction).

## Baseline to beat (real kiko)
- Binary/package size: TODO
- Install size: TODO
- Idle RSS: TODO
- RSS during stream: TODO
- Startup time: TODO
- 5xx/timeout rate (if known): TODO

## Fixtures to capture (sanitized)
Save request/response pairs under `embedded/tests/fixtures/`.
- [ ] OpenAI non-stream chat completion
- [ ] OpenAI stream chat completion (SSE)
- [ ] OpenAI tool/function calling (real shape)
- [ ] Gemini generateContent non-stream
- [ ] Gemini stream (if used)
- [ ] Error cases: 429 + Retry-After, 5xx, timeout/partial
- [ ] Large/edge payloads (sanitized)

## Decisions / [P0] closures
- [ ] P0 items in `embedded/docs/SPEC.md` resolved (list here)
- [x] Confirmed from DB: streaming + tools are common; inputs can be very large; multiple providers/models in use.
