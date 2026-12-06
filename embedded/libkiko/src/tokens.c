/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * tokens.c - fallback token estimate (bytes/4 ceiling).
 */

#include "kiko/tokens.h"

uint64_t kiko_tokens_estimate_text(const char *s, size_t len)
{
    if (!s || len == 0) return 0;
    return (uint64_t)((len + 3) / 4);
}
