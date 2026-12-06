/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * str.h - non-owning string slices for parsing without copies.
 *
 * Why: parsing HTTP/SSE/JSON often needs "look at this range" without malloc.
 * kiko_str points at existing bytes (not owned, not NUL-terminated). The caller
 * must ensure the backing memory outlives the slice.
 */
#ifndef KIKO_STR_H
#define KIKO_STR_H

#include <stddef.h>

typedef struct {
    const char *ptr;
    size_t len;
} kiko_str;

/* Make a slice from pointer + length. */
kiko_str kiko_str_n(const char *ptr, size_t len);

/* Make a slice from a NUL-terminated C string (strlen). s==NULL -> empty slice. */
kiko_str kiko_str_c(const char *s);

/* Return 1 if slices are equal (byte-for-byte), else 0. */
int kiko_str_eq(kiko_str a, kiko_str b);

/* Return 1 if a starts with prefix, else 0. */
int kiko_str_startswith(kiko_str a, kiko_str prefix);

/* Return 1 if slice equals NUL-terminated C string, else 0. */
int kiko_str_eq_c(kiko_str a, const char *s);

#endif
