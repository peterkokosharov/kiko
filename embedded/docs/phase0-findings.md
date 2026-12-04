# Phase 0 findings (owner)

Status: TODO (fill with real measurements; do not include secrets/tokens/real user data)

## Environment
- Date:
- Machine/router:
- OpenWRT version / target:
- Real kiko version/commit:
- Config summary (sanitized):

## Real usage (from logs/metrics)
- Top endpoints used:
- Models used:
- Streaming used? (% / examples):
- Tools/function calling used?:
- Max request/response sizes observed:
- Typical latency / timeout behavior:

## Quirks / compatibility notes
- Clients quirks:
- Upstream quirks:
- Error/retry cases seen (429/5xx/timeout):

## Baseline to beat (real kiko)
- Binary/package size:
- Install size:
- Idle RSS:
- RSS during stream:
- Startup time:
- 5xx/timeout rate (if known):

## Fixtures to capture (sanitized)
Save request/response pairs under `embedded/tests/fixtures/`.
- [ ] OpenAI non-stream chat completion
- [ ] OpenAI stream chat completion (SSE)
- [ ] OpenAI tool/function calling (if used)
- [ ] Gemini generateContent non-stream
- [ ] Gemini stream (if used)
- [ ] Error cases: 429 + Retry-After, 5xx, timeout/partial
- [ ] Large/edge payloads (sanitized)

## Decisions / [P0] closures
- [ ] P0 items in `embedded/docs/SPEC.md` resolved (list here)
