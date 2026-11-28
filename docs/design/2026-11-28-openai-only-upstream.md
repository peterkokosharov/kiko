<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-opus-5-5 -->

# kiko upstream = OpenAI chat completions only - design

Status: design, 2026-11-28. Owner decision of the same day: kiko talks **only the OpenAI chat-completions format
to upstream providers**. The native Gemini translation (`providers/gemini.py`) goes; Gemini is reached through
its OpenAI-compatible endpoint `https://generativelanguage.googleapis.com/v1beta/openai/` (Bearer GEMINI key).
The client-facing fronts stay: Anthropic `/v1/messages`, `/v1/chat/completions`, `/v1/responses` and the
Gemini-CLI front (`gemini_front.py`). "OpenAI only" is about the upstream side. The future C/OpenWrt kiko
implements only this format. Input: `docs/research/2026-11-28-openai-format-only.md`.

## 1. What changes

| Before | After |
|---|---|
| two upstream kinds: `openai` (`openai_compat.py`) and `gemini` (`gemini.py`, 468 lines) | one kind: `openai`; `gemini.py` deleted |
| `to_openai` builds the body from a **whitelist**; everything else is dropped | structural fields are translated, **client extras pass through**, minus a per-provider **deny-list** |
| quirks as code branches and `flags` (`mistral`, `stream_usage`, `max_tokens_field`) | a **quirks table** (`providers/quirks.py`): plain data rules, one test per rule |
| thinking text, reasoning extras and Gemini signatures lost on the OpenAI path | carried losslessly through the Anthropic pivot and back (section 3) |
| providers: nvidia, groq, dashscope, openai, mistral, gemini(native) | + deepseek, xai (fixed base); azure, ollama, vllm, llamacpp, lmstudio (base from the row); gemini via OpenAI compat. OpenRouter stays not offered (owner rule in `resolver.py`); its `reasoning_details` still round-trip for a custom endpoint |

Kept on purpose: the internal pivot is still the Anthropic Messages body (Claude Code is the main client), the
`/v1/messages` front with all its Anthropic semantics, and the per-model flags (`thinking`, `toolshim`, `timeout`,
`max_tokens_cap`). kiko-lite has no native Anthropic upstream today; nothing about Anthropic is removed.

## 2. Pass-through instead of whitelist

The pivot body is Anthropic-shaped. Its Anthropic fields (`system`, `messages`, `tools`, `tool_choice`,
`max_tokens`, `stop_sequences`, `temperature`, `top_p`, `stream`) are **translated** as before. Fields with only
an Anthropic meaning (`metadata`, `top_k`, `cache_control`, `betas`, `context_management` ...) are **not**
forwarded: an OpenAI upstream would answer 400 to them, and Claude Code adds new ones without notice.

What passes through is the set of fields a client sent **in OpenAI terms**:

* The chat front (`/v1/chat/completions`) copies every top-level field it does not translate itself
  (`reasoning_effort`, `response_format`, `seed`, `parallel_tool_calls`, `frequency_penalty`, `logprobs`,
  `chat_template_kwargs`, `thinking`, `prompt_cache_key`, `service_tier`, `provider`, `models`, `extra_body`,
  `google`, `nvext` ...) unchanged into the pivot key `kiko_openai` (an object).
* An Anthropic-front client may send `kiko_openai` itself (documented escape hatch).
* `to_openai` merges `kiko_openai` into the upstream body. It never overrides `model`, `messages`, `stream`,
  `stream_options`, `tools`, `tool_choice`, and drops the global deny set (`api_key`, `api_base`, `base_url`,
  `api_version`, `extra_headers`, `custom_llm_provider`, `kiko_openai`): client fields must never steer where
  kiko sends a request or which key it uses.
* `extra_body`: for Gemini it stays a literal `extra_body` object (Google's wire format,
  `extra_body.google.*`, e.g. `thinking_config`, `cached_content`); a top-level `google` object is moved into
  `extra_body.google`. For every other provider the contents of a literal `extra_body` are merged flat (what
  the OpenAI SDK does on the client).
* Then the provider's deny-list and other quirks run over the **whole** body, so a pass-through field the
  provider rejects (Groq `logprobs`, Mistral `stream_options` ...) is removed.
* From the Anthropic front, `thinking` is forwarded only where the quirk `forward_thinking` says so (DeepSeek:
  `{"type": "enabled"}`); the per-model `thinking` flag (NVIDIA `chat_template_kwargs`, `/no_think`) is unchanged.

## 3. Provider extras through the Anthropic pivot (lossless round trip)

The pivot has no field for provider extras, so each extra gets a carrier that Anthropic clients echo verbatim:

| Extra (OpenAI wire) | Carrier in the pivot | Back to the upstream |
|---|---|---|
| `tool_calls[i].extra_content.google.thought_signature` (Gemini; only on the first call of a parallel group) | tool_use id `toolu_<upstream id>__thought__<urlsafe b64>` (the proven id-suffix method, now in `openai_compat`) | `extra_content.google.thought_signature` on exactly that call, only for providers with `tool_signatures: google` |
| `message.reasoning_content` / `message.reasoning` (DeepSeek, vLLM, llama.cpp, OpenRouter ...) | `thinking` block, `signature = "kiko.<field name>"` (stream: one `signature_delta` at block end) | the same field on the assistant message, unless the provider denies it (`drop_message_fields`) |
| `message.reasoning_details` (OpenRouter encrypted reasoning) | `redacted_thinking` block, `data = "kiko1." + urlsafe b64(JSON)` | merged back into the assistant message, unless denied |

DeepSeek needs `reasoning_content` back when tools are used (else 400); that now works. Real Anthropic
thinking signatures (no `kiko.` prefix) are still dropped toward OpenAI upstreams.

Fronts:
* Anthropic front: carriers as above (Claude Code echoes ids, thinking signatures and redacted blocks).
* Chat front: speaks the OpenAI fields directly. Response: tool call `id` without the suffix plus
  `extra_content`; `reasoning_content` (or the carried field name) and `reasoning_details` on the message;
  stream: `delta.reasoning_content`, `extra_content` on the first tool-call fragment, `reasoning_details` in a
  delta. Request: the same fields are turned back into the carriers.
* Gemini-CLI front: `thoughtSignature` on `functionCall` parts <-> id suffix (now through `openai_compat`
  helpers; the streamed `functionCall` now carries its signature too, it was lost before).

A missing signature on a Gemini 3+ assistant turn (history from another provider or fabricated) gets Google's
documented dummy `skip_thought_signature_validator` on the first call of that turn, as the native adapter did
(logged at info).

## 4. Quirks table (`providers/quirks.py`)

Plain data keyed by quirk-set name; a provider entry names its set (`"quirks": "mistral"`), a custom endpoint
uses `custom` (no rules). Rules (all optional):

| Rule | Meaning | Used by |
|---|---|---|
| `drop` | top-level fields removed | groq (`logprobs`, `logit_bias`, `top_logprobs`), ollama (`tool_choice`, `logit_bias`, `user`, `n`) |
| `drop_message_fields` | fields removed from every message | groq (`name`), mistral, openai, azure, gemini, groq (`reasoning_*`) |
| `rename` | field renamed | openai, azure: `max_tokens` -> `max_completion_tokens` |
| `stream_usage: false` | no `stream_options` | mistral (422 otherwise) |
| `tool_choice_map` | value mapped | mistral: `required` / named -> `any` |
| `schema_strip` | keys removed from tool schemas at any depth | mistral: `$id`, `$schema` |
| `defaults_with_tools` | set when tools are present and the field is absent | vllm: `tool_choice: auto` (older vLLM defaults to none) |
| `min_temperature` | temperature raised to at least this | groq: 0 -> 1e-8 |
| `model_rules` | `[glob, rules]` merged for matching upstream model ids | xai: grok-4 reasoning models drop penalties, `stop`, `reasoning_effort` [memory] |
| `extra_body: nest` | keep literal `extra_body` (else merged flat) | gemini |
| `tool_signatures: google` | send `extra_content.google.thought_signature`; dummy for Gemini 3+ | gemini |
| `forward_thinking` | Anthropic `thinking` -> `{"type": ...}` | deepseek |
| `query` | URL query added unless the base is the v1 API | azure: `api-version` for legacy `/deployments/` URLs |
| `key_optional` | no key configured -> send a placeholder | ollama, vllm, llamacpp, lmstudio |
| `note` | text for people (doctor, docs); no effect | vllm (`--enable-auto-tool-choice --tool-call-parser`), llamacpp (`--jinja`) |

The old `flags` (`max_tokens_field`, `stream_usage`, `mistral`) still work for hand-written provider tables
(they are turned into the same rules). A provider entry with the old `kind: "gemini"` (hand-written runtime
table) is normalised at load: kind `openai`, base `.../v1beta/openai`, Bearer, quirk set `gemini`.

## 5. Data migration (schema v12)

* `providers` rows whose `api_base` is on `generativelanguage.googleapis.com` without `/openai` in the path get
  `https://generativelanguage.googleapis.com/v1beta/openai`.
* Model rows of a custom provider (not `gemini/` or `google/`) whose `api_base` is the native Gemini root get the
  same new base (kiko-lite sends those to `/chat/completions`, which only exists under `/v1beta/openai`).
* Model rows `gemini/...` / `google/...` are **not** changed: kiko-lite ignores their `api_base` (fixed base)
  and kiko-full (LiteLLM, same database) still reads them as native `gemini/` models.
* Every changed value is recorded in `settings` key `migration.v12.gemini` (JSON: table, key, old, new), so
  nothing is lost and the change can be undone by hand. One transaction; a v11 database opened read-only is
  served as before.
* Exchange: the LiteLLM export of a Gemini row stays `gemini/<id>` without `api_base` (valid LiteLLM); the
  import of `gemini/<id>` with the native base no longer reports a "dropped" note (same host); an `openai/`
  entry pointing at the compat URL imports as `gemini/`. New providers get their LiteLLM prefixes (`deepseek`,
  `xai`, `azure`, `ollama_chat`, `hosted_vllm`, `lm_studio`; llama.cpp as `openai` + base).

## 6. Removed

`providers/gemini.py` (468 lines: native request/response/stream translation, schema sanitiser,
`GeminiStreamError`, endpoint/version logic), the `kind == "gemini"` branch and imports in `app.py`, and the
tests that exercised the native wire. The id-suffix helpers (`SIG_SEP`, dummy signature) move to
`openai_compat.py`; `gemini_front.py` imports them from there.

## 7. Risks

1. Gemini OpenAI compat is **beta**; the signature field name is confirmed on the Vertex page and in community
   reports only. Needs a live Gemini 3 tool loop (parallel and sequential) before the owner relies on it.
2. Claude Code must echo `redacted_thinking` blocks and `kiko.` thinking signatures to non-Claude models; it does
   for Claude models (unverified for this exact case). If it drops them, DeepSeek-with-tools via `/v1/messages`
   fails on turn 2 as before (no regression).
3. A streamed Gemini tool call whose `extra_content` arrives after its name cannot change the id already sent;
   logged as a warning. Gemini sends a call whole in one chunk today.
4. Pass-through means a chat client can now send any OpenAI field; an unknown one the upstream rejects is a 400
   from the upstream (was silently dropped). Deny-lists cover the known cases.
5. Quirks marked [memory] (xai model rules, Azure legacy api-version) are not verified against live endpoints.
6. A user-added provider named like a new built-in (`deepseek`, `xai`) now gets the built-in fixed
   base (its key goes to the real provider; an own proxy base is no longer used for that name).
7. In a stream the `redacted_thinking` block with `reasoning_details` comes last (the details are complete only at
   the end); non-stream puts it before the text. Order does not matter for the round trip.
8. Azure and the local servers are reached only through a model row: a bare `azure/x` or `ollama/x` from a client is
   a 404 (no empty base URL, no localhost reach without a configured model).
