# Is "OpenAI chat-completions format only" viable for kiko and rex?

Date: 2026-11-28. Author: research agent (claude-sonnet-5-5). Status: research input for the owner's decision; no code changed.

All provider facts come from the official pages listed in the Sources footer, fetched 2026-11-28. Items marked
**[unverified]** were not confirmed on an official page (community reports, memory, or the page was silent).
Doc pages were read through a summarising fetch tool, so exact wording may differ; re-check anything load-bearing.

## 1. Verdict

**Viable, with three conditions. Not viable as a pure "drop adapters, forward the JSON" move.**

1. For the open and hosted-open-model world (NIM, Groq, DeepSeek, Mistral, OpenRouter, Ollama, vLLM, llama.cpp,
   LM Studio, Azure, xAI) OpenAI chat-completions is the de-facto common wire. kiko already runs these through one
   generic path (`providers/openai_compat.py`) plus a flags table. Nothing is lost by making that the only kind.
2. For **Gemini** it is viable and officially supported (beta), but only if the gateway passes
   `extra_content.google.*` (thought signatures) through unchanged and lets `extra_body.google.*` through. Without
   that, Gemini 3+ multi-turn tool calling breaks with HTTP 400. The native adapter can then go.
3. For **Anthropic models** it is **not** a lossless replacement. Anthropic itself says the compat layer is "primarily
   intended to test and compare model capabilities, and is not considered a long-term or production-ready solution
   for most use cases". It has no prompt caching, no returned thinking, no `json_object` mode, no PDFs/citations.
   For Claude Code at work, native `/v1/messages` must stay (as pass-through at least).

Key architectural fact found in the code: kiko's **internal pivot is the Anthropic Messages shape** (Claude Code is the
primary client). Fronts: `/v1/messages`, `/v1/chat/completions`, `/v1/responses`, Gemini `generateContent`. Backends:
`openai_compat` and `gemini`. So "OpenAI only" can only mean "OpenAI-only on the **upstream** side". The **front**
side (Anthropic, Responses, Gemini wire for the CLIs) is a separate decision and is not covered by this research.

## 2. What we lose (ranked)

1. **Anthropic prompt caching** (`cache_control`): not supported on the compat endpoint; `usage.prompt_tokens_details`
   is always empty, so cache-hit accounting is gone. Large cost and latency effect for agent loops (Claude Code, rex).
2. **Anthropic thinking**: the response never includes thinking; `adaptive` returns 400; `reasoning_effort` is ignored;
   `thinking` must be sent as an extra body field. Thinking blocks and signatures cannot round-trip.
3. **Gemini thought signatures and Gemini-only knobs** (`cached_content`, `thinking_config`, safety settings): only via
   `extra_content` / `extra_body.google`. Drop them in a whitelist and Gemini 3+ tool loops return 400. Gemini
   OpenAI-compat is still labelled **beta**.
4. **Structured output and forced tools on Claude**: `response_format` accepts only `json_schema` with `strict:true`
   (`json_object`/`text` give 400); `strict` on tools is ignored; forced `tool_choice` (`required`/named) gives 400 on
   Claude Opus 5.5, Sonnet 5.5, Fable 5.1/5.2, Mythos 5.1/5.2 (use `auto`). Audio and file parts: 400. `n` must be 1.
5. **Usage/cost fidelity**: Anthropic compat returns empty `*_tokens_details`; OpenRouter adds `cost`; DeepSeek, xAI,
   Mistral report cached tokens in different places [partly unverified]. Billing in kiko must tolerate absent/extra fields.
6. **Server-side tools and multimodal extras** (Anthropic web_search, citations; Gemini grounding, audio, video):
   no OpenAI-wire equivalent; already dropped by `to_openai` today.
7. **System message position**: Anthropic compat hoists all system/developer messages to the top (joined with `\n`).

## 3. Provider table

Legend: "silent" = the fetched page did not say. All auth is `Authorization: Bearer <key>` unless noted.

### 3a. Hosted providers

| Provider | Base URL / auth | Endpoints | Tools, tool_choice, parallel | response_format | Vision |
|---|---|---|---|---|---|
| **Google Gemini API** (AI Studio, not Vertex) | `https://generativelanguage.googleapis.com/v1beta/openai/` ; Gemini key as Bearer | chat/completions, embeddings, images/generations, batches (no file upload/download), models list + retrieve | OpenAI `tools`; `tool_choice:"auto"` shown; parallel and other tool_choice values not on the page [unverified]. Signature only on the **first** functionCall of a parallel group; missing -> 400 on Gemini 3/4 | json_schema via `beta.chat.completions.parse` | `image_url` base64 data URI; `input_audio` |
| **Google Vertex AI** (separate) | OpenAI-compatible endpoint; URL and OAuth bearer token not on the fetched page [unverified] | chat completions, generateContent with OpenAI syntax, function calling | `tools`, `tool_choice`, `web_search_options`; community reports 400s on some new Flash models even with signature [unverified, forum] | `response_format` | `text`, `image_url` |
| **Anthropic** (OpenAI SDK compat) | `https://api.anthropic.com/v1/` ; Claude API key as Bearer; personal/service-account keys also need header `anthropic-workspace-id` | chat/completions only documented (no embeddings or models list on that page) | tools full; `parallel_tool_calls` full; `auto` ok; `required`/named ok except **400** on Opus 5.5, Sonnet 5.5, Fable/Mythos 5.1/5.2; `strict` ignored | only `json_schema` + `strict:true`; `json_object`/`text` -> 400 | `image_url` url/base64 (`detail` ignored); `input_audio` and `file` -> 400 |
| **Mistral** | `https://api.mistral.ai/v1` (from kiko table, matches litellm; not on the fetched page) | chat/completions, embeddings, models, FIM, responses | `tool_choice` auto/none/any/required/named; `parallel_tool_calls` default true | text, `json_object`, `json_schema` (name + schema_definition, strict optional) | model dependent [unverified] |
| **NVIDIA NIM / build.nvidia.com** | `https://integrate.api.nvidia.com/v1` ; Bearer `nvapi-...` [auth not on fetched page] | hosted: chat/completions; self-hosted NIM: chat, completions, responses, models, plus Anthropic `/v1/messages` pass-through | tools on chat/completions; tool_choice and parallel depend on the engine (vLLM/SGLang) [unverified] | `nvext` / guided_json [unverified] | model dependent |
| **Groq** | `https://api.groq.com/openai/v1` | chat completions, Responses API, audio | tools, structured outputs, reasoning, caching exist but are only in the nav menu of the compat page [unverified] | not on page | text + image in Responses |
| **DeepSeek** | `https://api.deepseek.com` (OpenAI) and `https://api.deepseek.com/anthropic` (Anthropic format) | chat/completions (others silent) | tools; in thinking mode with tools **all earlier `reasoning_content` must be passed back**, else 400 | JSON output (details silent) | silent |
| **xAI** | `https://api.x.ai/v1` | chat/completions, Responses (recommended) | `tool_choice` auto/required/none/named (chat shape `{type:function,function:{name}}`); parallel on by default, `parallel_tool_calls:false` to disable; a streamed tool call arrives whole in one chunk; max 1000 tools | silent | `image_url` https or data URI, 25 MiB, detail auto/low/high |
| **OpenRouter** | `https://openrouter.ai/api/v1` ; optional `HTTP-Referer`, `X-OpenRouter-Title` / `X-Title` | chat/completions, responses, `GET /generation` | tools; `tool_choice` none/auto/named; unsupported params ignored, not rejected | `json_object`, `json_schema{name,strict,schema}` | yes |
| **Azure OpenAI (Foundry v1)** | `https://RESOURCE.openai.azure.com/openai/v1/` (also `.services.ai.azure.com/openai/v1/`) ; header `api-key: <key>` or `Authorization: Bearer <Entra token>` (scope `https://ai.azure.com/.default`) | v1 API: responses (recommended), chat/completions (also for DeepSeek/Grok deployments) | as OpenAI | as OpenAI (structured outputs) | as OpenAI |

### 3b. Hosted providers, continued (reasoning, caching, usage, quirks, status)

| Provider | Reasoning / thinking | Caching | Usage fields | Quirks and pass-through | Status |
|---|---|---|---|---|---|
| **Gemini API** | `reasoning_effort` minimal/low/medium/high (xhigh on some Gemini 4); maps to thinking_level (Gemini 3/4) or budget 1024/8192/24576 (2.5); `none` only on 2.5; not combinable with `extra_body.google.thinking_config` (`thinking_level`, `include_thoughts`) | `extra_body.google.cached_content` = `cachedContents/...` | `stream_options.include_usage` shown; cached-token field silent | Signature field is `extra_content.google.thought_signature` (named on the Vertex page; Gemini page only says "Gemini 3 supports thought signatures"); `service_tier` priority/flex; dummy `skip_thought_signature_validator` allowed for synthesised history; interleaving order matters (FC1+sig, FC2, FR1, FR2 ok; FC1, FR1, FC2, FR2 -> 400) | **beta** |
| **Vertex AI** | `reasoning_effort` or `extra_body.google.thinking_config`, `thought_tag_marker` | `extra_body.google.cached_content` | silent | Gemini features only inside `extra_body.google.*` and `extra_content.google.{thought, thought_signature, parts}`; anything outside is **ignored**; `detail` semantics differ before/after Gemini 3 | Gemini 3 Flash and 3.1 Pro listed "preview"; rest unlabelled |
| **Anthropic** | via extra body `thinking:{type:enabled,budget_tokens:N}` (min 1024, below max_tokens); on by default on Claude 5; **not returned in the response**; `adaptive` -> 400; `reasoning_effort` ignored | **not supported** | `prompt_tokens`, `completion_tokens`, `total_tokens`; `*_details` always empty | ignored: logprobs, seed, penalties, metadata, service_tier, store, user, modalities; `n`=1; temperature 0-1 (400 below 1 on Claude 4.7+); `top_p` only 0.99 on 4.7+; system messages hoisted | page metadata says **stable**, text says "not long-term or production-ready for most use cases" |
| **Mistral** | `reasoning_effort` none..max; `prompt_mode:"reasoning"` | `prompt_cache_key` (no description) | `prompt_tokens_details.cached_tokens`, `audio_tokens`, `prompt_audio_seconds` | kiko flags `stream_usage:false` (422 on `stream_options`, from litellm, not re-verified); extra `safe_prompt`, `guardrails`; kiko strips `$id`/`$schema` from tool schemas | GA [unverified] |
| **NVIDIA NIM** | model dependent; kiko uses `chat_template_kwargs.enable_thinking` and "/no_think" | silent | silent | engine decides features; catalog lists deepseek-v4-pro, gpt-oss-120b, kimi-k3, glm-5.3 | hosted page does not call itself OpenAI-compatible; de facto yes |
| **Groq** | silent | silent | silent | **400** on `logprobs`, `logit_bias`, `top_logprobs`, `messages[].name`, `n`!=1; temperature 0 -> 1e-8 | "mostly compatible" |
| **DeepSeek** | `thinking:{type:enabled}` + `reasoning_effort` (extra_body); response `reasoning_content`, stream `delta.reasoning_content` | context caching exists; usage fields silent | silent | thinking mode ignores temperature and penalties; top_p rules differ per model; models `deepseek-flash`, `deepseek-v4-pro` | GA [unverified] |
| **xAI** | silent | `prompt_tokens_details.cached_tokens` | `text_tokens, audio_tokens, image_tokens, cached_tokens` | docs: "Chat Completions is **deprecated** and delivers strictly worse performance than the Responses API" | chat/completions deprecated, still served |
| **OpenRouter** | `message.reasoning` (string) and `reasoning_details[]` (`reasoning.summary`, `reasoning.encrypted`) | `prompt_tokens_details.cached_tokens`, `cache_write_tokens`; `cache_control` not on fetched page | `cost`, `is_byok`, `cost_details`, `reasoning_tokens` | SSE **comment lines** must be ignored; usage once in the final chunk with non-empty choices; `finish_reason` normalised, raw in `native_finish_reason`; extra `provider`, `models`, `route`; response carries `provider` | GA [unverified] |
| **Azure OpenAI v1** | `reasoning_effort`, `max_completion_tokens` | automatic as OpenAI [unverified] | `completion_tokens_details.reasoning_tokens` | `model` = **deployment name**; no `api-version` on v1; preview features via headers; "new response objects may appear at any time, parse only what you need" | v1 **GA** (since Aug 2025) |

### 3c. Local / self-hosted servers

| Server | Base URL / auth | Endpoints | Tools | Structured output | Vision | Reasoning | Other |
|---|---|---|---|---|---|---|---|
| **Ollama** | local `http://localhost:11434/v1/` (key ignored but non-empty); cloud `https://ollama.com/v1` with `OLLAMA_API_KEY` | chat/completions, responses, completions, models, embeddings, audio | `tools` yes; **`tool_choice` NOT supported**; `n`, `logit_bias`, `user`, logprobs not supported | `response_format` / JSON mode | base64 only, **no image URLs** | `reasoning_effort` / `reasoning.effort`, mapped per model | `stream_options.include_usage` ok; context size not settable via API (Modelfile `num_ctx`); no status label |
| **vLLM** | `http://host:8000/v1` default [unverified]; `--api-key` | chat, completions, responses, embeddings, audio, `/v1/messages` | needs `--enable-auto-tool-choice` + `--tool-call-parser`; `tool_choice` auto, required (>=0.8.3), none, named (400 without a parser); parallel is model dependent, `false` rejected by some parsers | extra params [unverified] | model dependent | reasoning parser to `reasoning_content` [unverified on fetched page] | `user` ignored; streamed tool calls emitted whole per parser |
| **llama.cpp server** | `http://host:8080/v1` default [unverified]; `--api-key` (list) | chat, responses, embeddings, models | `--jinja` required; native handlers for many families, **generic handler** otherwise; parallel disabled by default (`parallel_tool_calls:true`); `tool_choice` and streaming tool calls not documented | `json_schema` / `grammar` on `/completion`; on chat unverified | check `/v1/models` for `multimodal` | `--reasoning-format deepseek` -> `message.reasoning_content` | `cache_prompt` default true; `timings` extra fields; KV-cache quantisation hurts tool calling |
| **LM Studio** | `http://localhost:1234/v1` ; auth on a separate page [unverified] | models, responses, chat/completions, embeddings, completions, decisions | other pages [unverified] | [unverified] | text + images | [unverified] | no status label |

## 4. Required pass-through rules (what replaces the adapters)

The gateway must stop being a **whitelist** on the OpenAI upstream path. Today `openai_compat.to_openai` builds the
body from a whitelist and drops everything else (its header comment says unknown client fields never reach the
upstream). Replace with **"normalise a few, forward the rest"**:

1. **Unknown request fields: forward unchanged** to OpenAI-kind upstreams, minus a small per-provider deny-list
   (Groq: `logprobs`, `logit_bias`, `top_logprobs`, `name`; Mistral: `stream_options`; Anthropic: `n`!=1, `json_object`).
   Provider-specific extras only travel this way: `thinking` (Anthropic, DeepSeek), `chat_template_kwargs` (NIM/vLLM),
   `google` (Gemini `extra_body`), `provider`/`models` (OpenRouter), `reasoning_effort`, `prompt_cache_key`,
   `service_tier`, `nvext`.
2. **Unknown response fields: forward unchanged** (OpenAI front) or keep in a side map (Anthropic front).
3. **Assistant message round-trip must be lossless** for:
   - `tool_calls[].extra_content` (Gemini `google.thought_signature`, also `thought`, `parts`)
   - `reasoning_content` (DeepSeek: **required back** with tools; llama.cpp, vLLM, others)
   - `reasoning` and `reasoning_details` (OpenRouter encrypted reasoning)
   - `refusal`, `annotations`, `audio`
   - tool call `id` exactly as issued

   Streaming deltas carry the same fields; the accumulator must merge `extra_content` and `reasoning_*` per tool-call index.
4. **Do not rewrite or invent ids** where a signature can live in a field. Kiko's current
   `toolu_<hex>__thought__<sig>` id suffix is a workaround for the **Anthropic front**, which has no field for it; on a
   pure OpenAI front use `extra_content`.
5. **SSE hygiene:** ignore comment lines (`: ...`), tolerate absent `[DONE]`, tolerate usage in a final chunk whose
   `choices` is non-empty (OpenRouter) or empty (OpenAI), handle `error` objects inside HTTP 200 streams.
6. **Usage:** read `prompt_tokens`, `completion_tokens`, `total_tokens` always; optional `prompt_tokens_details.cached_tokens`,
   `cache_write_tokens`, `completion_tokens_details.reasoning_tokens`, `cost`; never fail on absent or extra keys.
7. **Never inject synthetic signatures** unless history was fabricated by us (then `skip_thought_signature_validator`,
   and log it).

### Per-provider quirks table (replaces `kind` + `flags` code branches)

Plain data in the same file as `PROVIDERS`: `base_url`, `auth` (bearer | header:name | azure), `max_tokens_field`,
`drop_fields` (list), `force_fields` (dict), `tool_choice_map` (e.g. `required -> any` for Mistral, `unsupported` for
Ollama), `schema_strip` (`$id`, `$schema` for Mistral), `stream_usage` (bool), `thinking_style`
(`extra_body.thinking` | `reasoning_effort` | `chat_template_kwargs` | `google.thinking_config`), `reasoning_field`
(`reasoning_content` | `reasoning`), `tool_choice_forced_ok` (false for Claude 5.5-class models), `image_url_ok`
(Ollama: base64 only), `sse_comments` (bool), `api_version` (Azure: none on v1), `extra_headers` (Anthropic workspace id).
Some of these must be keyed by model, not provider (Anthropic forced tool_choice, temperature, top_p).

## 5. What would be removed and what must stay

### kiko (`gateway/kiko_lite`, read-only inspection)

Removable if Gemini goes via `/v1beta/openai/`:
- `providers/gemini.py` (468 lines): Anthropic <-> generateContent translation, `StreamTranslator`, schema sanitiser,
  `GeminiStreamError`, signature id-suffix logic (partly, see below).
- the `kind: "gemini"` branch in `providers/__init__.py` and its call site in `app.py`.

Must stay:
- **`gemini_front.py` (329 lines):** it is the **front** for the Gemini CLI (`/v1beta/models/{m}:generateContent`) and
  imports `providers.gemini` helpers (as `gp`) for the signature id suffix. Removing the backend adapter does not
  remove this; keep the small helper set or drop the Gemini-CLI front as a separate decision.
- The Anthropic Messages pivot, `chat_front`, `responses_front`, the `/v1/messages` pass-through for native Claude.
- `openai_compat.py` with the whitelist replaced by pass-through (section 4); `reasoning_content` handling (already
  there); Mistral/NVIDIA flags moved into the quirks table.
- A signature carrier on the Anthropic front: because the pivot is Anthropic Messages, Gemini `thought_signature`
  arriving as `extra_content` must still be mapped to something Claude Code echoes (the id suffix is the only proven
  carrier). The gain from removing Gemini translation is smaller than it looks while Claude Code is the main client.
- Native Anthropic upstream for Claude models (caching, thinking blocks, `cache_control`). The PROVIDERS table shows no
  Anthropic backend [verify how Claude traffic is routed before deleting anything].

### rex (`C:\private\rex\ai_runtime_rex\runtime\providers.py`, 456 lines, read-only inspection)

Its internal shape is already OpenAI chat; the `openai` provider needs no adapter (OpenAI, LiteLLM, kiko, NIM, vLLM,
Ollama, llama.cpp, OpenRouter). Adapters present:
- `anthropic_request` / `anthropic_events` / `anthropic_chat`: native Messages API. Sets per-model `max_tokens`
  defaults (32000 for sonnet/opus because tool-argument file writes were cut at 8192).
- `gemini_request` / `gemini_events` / `gemini_chat` plus `_gemini_schema`: native streamGenerateContent, per-client
  `signatures` dict (tool call id -> thoughtSignature).
- `make_llm(config)` selects `auto` / `openai` / `anthropic` / `gemini`.

Removable: the Gemini block (about 160 lines) once the engine keeps `extra_content` on stored assistant tool calls
(the engine's own OpenAI client must be checked for preserving unknown fields). The Anthropic block should **stay as an
optional adapter** (or route through kiko) if rex is to use Claude with caching or thinking.

## 6. Refactor plan (short)

kiko:
1. Add the **quirks table** (data) next to `PROVIDERS`; add providers `deepseek`, `xai`, `openrouter`, `ollama`, `vllm`,
   `llamacpp`, `lmstudio`, `azure`, and `gemini` with kind `openai` and base `.../v1beta/openai/`.
2. Change `openai_compat.to_openai` from whitelist to **allow-all minus deny-list**; merge `extra_body` fields flat.
3. Make the assistant-message path lossless for `extra_content`, `reasoning_content`, `reasoning`, `reasoning_details`;
   the streaming accumulator merges them per tool-call index.
4. Keep `providers/gemini.py` for one release behind a flag, A/B on a real Gemini 3 tool loop (parallel and sequential),
   then delete.
5. Add tests per quirk (Groq 400 fields, Mistral `any`, DeepSeek reasoning_content with tools, OpenRouter comment lines).
6. Decide separately: keep the `/v1/messages` front and a native Anthropic upstream (recommended: yes).

rex:
1. Ensure the engine OpenAI client preserves unknown message fields; add a test that round-trips `extra_content`.
2. Point the `gemini` provider at `/v1beta/openai/` with kind `openai`; delete the Gemini adapter after a live test.
3. Keep or demote `anthropic_chat` to an optional native adapter; document the caching/thinking loss otherwise.
4. Reuse the same quirks table (one source, per the kikolib single-source rule), not a second copy.

## 7. Risks

1. **Gemini OpenAI compat is beta**, and its page has inconsistencies (nested `extra_body`, `/openai/` missing in one
   example). The signature field name is confirmed only on the Vertex page and community threads; re-test live.
2. **Silent field dropping** by anything in between (OpenAI SDK clients, LiteLLM, proxies) is the main failure mode;
   signatures and `reasoning_content` vanish and turn 2 returns HTTP 400. Pass-through must be end to end, including rex's client.
3. **Anthropic compat behaviour changes by model** (forced tool_choice 400 on 5.5-class models; temperature/top_p 400
   on 4.7+). Anthropic can change this layer; it is explicitly not their priority.
4. **Cost blind spot:** no caching on the Anthropic compat path; for agent loops on Claude this can multiply input cost
   [magnitude not measured here].
5. **xAI deprecates chat/completions** in favour of Responses; Azure recommends Responses too; Ollama and LM Studio
   support Responses. "OpenAI format" may need to mean "chat/completions now, Responses later". kiko already has a
   `/v1/responses` front.
6. **Local servers differ by flags and model:** vLLM needs `--enable-auto-tool-choice`, llama.cpp needs `--jinja`,
   Ollama has no `tool_choice`; failures look like "the model ignores tools", not errors. Needs a capability probe or per-model flags.
7. **Alternative worth noting:** several vendors also expose an **Anthropic-compatible** endpoint (DeepSeek `/anthropic`,
   NIM `/v1/messages`, vLLM `/v1/messages`). Since kiko's pivot is Anthropic Messages, Anthropic-in/Anthropic-out
   pass-through to those may be lossless for Claude Code. Not evaluated beyond noting that it exists.
8. Docs were read through a summarising tool; several pages were silent on details asked for (marked unverified).

## Sources (URL, accessed 2026-11-28)

- Gemini OpenAI compatibility: https://ai.google.dev/gemini-api/docs/openai (301 to https://aistudio.google.com/docs/openai), 2026-11-28
- Gemini thought signatures (generateContent): https://aistudio.google.com/docs/thought-signatures?generate-content=true, 2026-11-28 (OpenAI-format field name not on this page)
- Gemini thought signatures (Interactions API variant): https://aistudio.google.com/docs/thought-signatures, 2026-11-28 (not about OpenAI compat)
- `extra_content.google.thought_signature` reports, community, **unverified**, seen via web search results only: https://discuss.ai.google.dev/t/openai-api-compatibility-broken-due-to-thought-signature-on-gemini-3-pro-preview/109823 , https://github.com/microsoft/vscode/issues/296713 , https://github.com/openai/codex/issues/7519 , 2026-11-28
- Vertex AI OpenAI compatibility: https://docs.cloud.google.com/vertex-ai/generative-ai/docs/migrate/openai/overview, 2026-11-28
- Anthropic OpenAI SDK compatibility: https://platform.claude.com/docs/en/api/openai-sdk (301 from the docs.claude.com/en/api/openai-sdk URL), 2026-11-28
- Mistral API reference: https://docs.mistral.ai/api/ and https://docs.mistral.ai/api/endpoint/chat (first 100000 of 110314 chars read), 2026-11-28; Mistral base URL and the 422 on stream_options come from kiko's own comments (litellm port), not re-verified
- NVIDIA hosted API reference: https://docs.api.nvidia.com/nim/reference/llm-apis, 2026-11-28
- NVIDIA NIM LLM API reference: https://docs.nvidia.com/nim/large-language-models/latest/api-reference.html, 2026-11-28
- Groq OpenAI compatibility: https://console.groq.com/docs/openai, 2026-11-28
- DeepSeek API: https://api-docs.deepseek.com/ and https://api-docs.deepseek.com/guides/thinking_mode, 2026-11-28
- xAI chat completions: https://docs.x.ai/docs/guides/chat-completions ; function calling: https://docs.x.ai/docs/guides/function-calling, 2026-11-28
- OpenRouter API overview: https://openrouter.ai/docs/api-reference/overview, 2026-11-28
- Ollama OpenAI compatibility: https://github.com/ollama/ollama/blob/main/docs/api/openai-compatibility.mdx, 2026-11-28 (the older docs/openai.md path returned 404)
- vLLM online serving: https://docs.vllm.ai/en/latest/serving/online_serving/ ; tool calling: https://docs.vllm.ai/en/latest/features/tool_calling/, 2026-11-28
- llama.cpp server: https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md (truncated) ; function calling: https://github.com/ggml-org/llama.cpp/blob/master/docs/function-calling.md, 2026-11-28
- LM Studio OpenAI compatibility: https://lmstudio.ai/docs/developer/openai-compat, 2026-11-28
- Azure OpenAI v1 API: https://learn.microsoft.com/en-us/azure/ai-foundry/openai/api-version-lifecycle (page dated 2026-05-13), 2026-11-28
- Code read (local, read-only): `kiko-src/gateway/kiko_lite/providers/{__init__,gemini,openai_compat}.py`, `gemini_front.py`, `app.py` routes; `C:\private\rex\ai_runtime_rex\runtime\providers.py`, 2026-11-28
