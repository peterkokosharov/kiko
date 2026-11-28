# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Opus
# AI models: claude-opus-5-5
"""kiko-lite provider table: every upstream speaks OpenAI chat completions (``providers/openai_compat.py``).

kiko talks only the OpenAI chat-completions format upstream (owner decision 2026-11-28,
docs/design/2026-11-28-openai-only-upstream.md); the native Gemini adapter was removed, Gemini is reached through
its OpenAI-compatible endpoint. The table is plain data (one dict per provider), not classes:

* ``base_url``  API root; ``/chat/completions`` is appended (plus the quirk set's ``query`` where it applies).
  For the providers in ``BASE_OVERRIDABLE`` a model row's own api_base replaces it (local servers: the default
  is the server's usual localhost port; azure has none and needs the row's base).
* ``kind``      always "openai" (an old hand-written ``kind: "gemini"`` entry is normalised by ``normalize_entry``).
* ``key_names`` env / keystore names tried in order (``kikolib.keystore.get_secret``).
* ``auth``      "bearer" (Authorization: Bearer <key>) or "header:<Name>" (key in that header).
* ``quirks``    name of the rule set in ``providers/quirks.py`` (deny-lists, renames, defaults ...).
* ``flags``     per-model switches set by the resolver (``thinking``, ``toolshim``, ``timeout``,
  ``max_tokens_cap``); the old provider flags ``max_tokens_field`` / ``stream_usage`` / ``mistral`` still work
  in hand-written tables (``quirks.rules_for`` turns them into rules).

Base URLs marked [memory] were written from memory and not verified against the provider docs.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

GEMINI_NATIVE_HOST = "generativelanguage.googleapis.com"
GEMINI_OPENAI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"


def _p(base: str, keys: list[str], quirks: str, auth: str = "bearer") -> dict[str, Any]:
    return {"base_url": base, "kind": "openai", "key_names": keys, "auth": auth, "flags": {}, "quirks": quirks}


PROVIDERS: dict[str, dict[str, Any]] = {
    # [memory] NVIDIA NIM hosted API (build.nvidia.com), OpenAI compatible
    "nvidia": _p("https://integrate.api.nvidia.com/v1", ["NVIDIA_API_KEY"], "nvidia"),
    # [memory] Groq OpenAI compatible endpoint
    "groq": _p("https://api.groq.com/openai/v1", ["GROQ_API_KEY"], "groq"),
    # [memory] Alibaba Model Studio (DashScope) international compatible mode; mainland China uses
    # https://dashscope.aliyuncs.com/compatible-mode/v1
    "dashscope": _p("https://dashscope-intl.aliyuncs.com/compatible-mode/v1", ["DASHSCOPE_API_KEY"], "dashscope"),
    # [memory] OpenAI; newer models reject max_tokens (quirk set "openai")
    "openai": _p("https://api.openai.com/v1", ["OPENAI_API_KEY"], "openai"),
    # Mistral La Plateforme, OpenAI compatible. Ported from litellm/llms/mistral/chat/transformation.py
    # (base https://api.mistral.ai/v1, key MISTRAL_API_KEY); its quirks are in providers/quirks.py
    "mistral": _p("https://api.mistral.ai/v1", ["MISTRAL_API_KEY"], "mistral"),
    # Gemini API (AI Studio) OpenAI compatibility (beta), Bearer = the Gemini key
    "gemini": _p(GEMINI_OPENAI_BASE, ["GEMINI_API_KEY", "GOOGLE_API_KEY"], "gemini"),
    # DeepSeek (OpenAI format; https://api.deepseek.com/anthropic is its Anthropic-format twin)
    "deepseek": _p("https://api.deepseek.com", ["DEEPSEEK_API_KEY"], "deepseek"),
    # xAI (chat/completions is deprecated by xAI in favour of Responses but still served)
    "xai": _p("https://api.x.ai/v1", ["XAI_API_KEY"], "xai"),
    # Azure OpenAI v1 API: https://RESOURCE.openai.azure.com/openai/v1 from the model row; the model id is the
    # deployment name; key in the api-key header
    "azure": _p("", ["AZURE_API_KEY"], "azure", "header:api-key"),
    # OpenRouter (owner 2026-11-28: available again, profile FREE by default, user-editable): one key, many models,
    # upstream ids keep their own "/" (openrouter/<vendor>/<model>)
    "openrouter": _p("https://openrouter.ai/api/v1", ["OPENROUTER_API_KEY"], "openrouter"),
    # local servers: the row's api_base, else the server's usual port
    "ollama": _p("http://localhost:11434/v1", ["OLLAMA_API_KEY"], "ollama"),
    "vllm": _p("http://localhost:8000/v1", ["VLLM_API_KEY"], "vllm"),
    "llamacpp": _p("http://localhost:8080/v1", ["LLAMACPP_API_KEY"], "llamacpp"),
    "lmstudio": _p("http://localhost:1234/v1", ["LMSTUDIO_API_KEY"], "lmstudio"),
}

ALIASES: dict[str, str] = {"qwen": "dashscope", "google": "gemini", "nvidia_nim": "nvidia", "llama_cpp": "llamacpp",
                           "lm_studio": "lmstudio", "hosted_vllm": "vllm", "ollama_chat": "ollama"}

# The one list of providers kiko-lite knows itself is PROVIDERS; the prefix table of the resolver, the fixed-base
# list of the web form and the CLI and their hint texts are all derived from it (and ALIASES) below.
# These honour a row's own api_base (proxy, Azure resource, local server); for the others kiko fixes the base.
BASE_OVERRIDABLE: frozenset[str] = frozenset({"openai", "azure", "ollama", "vllm", "llamacpp", "lmstudio"})


def prefix_table() -> dict[str, str]:
    """Every provider prefix kiko-lite understands (names and aliases) -> canonical provider name."""
    return {**{n: n for n in PROVIDERS}, **ALIASES}


def fixed_base_names() -> list[str]:
    """Providers whose API base kiko fixes (a row's own api_base is refused), in table order."""
    return [n for n in PROVIDERS if n not in BASE_OVERRIDABLE]


def fixed_base_provider(prefix: str) -> str | None:
    """The canonical fixed-base provider a prefix (name or alias, any case) stands for, else None."""
    canonical = prefix_table().get((prefix or "").strip().lower())
    return canonical if canonical in fixed_base_names() else None


def fixed_base_hint() -> str:
    """'nvidia, groq, dashscope, mistral, gemini, ...' (derived from PROVIDERS)."""
    names = fixed_base_names()
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def lookup(name: str, table: Mapping[str, Mapping[str, Any]] | None = None) -> tuple[str, Mapping[str, Any]] | None:
    """(canonical name, entry) for a provider name or alias (case-insensitive); None if unknown."""
    table = PROVIDERS if table is None else table
    key = (name or "").strip().lower()
    key = ALIASES.get(key, key) if key not in table else key
    entry = table.get(key)
    return (key, entry) if entry is not None else None


def normalize_entry(entry: Mapping[str, Any]) -> Mapping[str, Any]:
    """An entry as the gateway serves it. The old native ``kind: "gemini"`` (hand-written tables) becomes the
    OpenAI-compatible Gemini endpoint: kind openai, base ``<root>/v1beta/openai``, Bearer auth, quirk set gemini.
    Any other entry is returned as is (the same object)."""
    if entry.get("kind", "openai") != "gemini":
        return entry
    base = str(entry.get("base_url") or GEMINI_OPENAI_BASE).rstrip("/")
    if "/openai" not in urlsplit(base).path:
        base += "/v1beta/openai"
    return {**entry, "kind": "openai", "base_url": base, "auth": "bearer", "quirks": "gemini"}
