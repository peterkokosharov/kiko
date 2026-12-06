/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * tokens.h - fallback token estimate (bytes/4). Stub header (L12).
 */
#ifndef KIKO_TOKENS_H
#define KIKO_TOKENS_H

#include <stddef.h>
#include <stdint.h>

uint64_t kiko_tokens_estimate_text(const char *s, size_t len);

#endif
