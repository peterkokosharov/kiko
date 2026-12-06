/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * str.c - non-owning string slices.
 */

#include "kiko/str.h"

#include <string.h>

kiko_str kiko_str_n(const char *ptr, size_t len)
{
    kiko_str s;
    s.ptr = ptr;
    s.len = len;
    return s;
}

kiko_str kiko_str_c(const char *s)
{
    if (!s) return kiko_str_n(NULL, 0);
    return kiko_str_n(s, strlen(s));
}

int kiko_str_eq(kiko_str a, kiko_str b)
{
    if (a.len != b.len) return 0;
    if (a.len == 0) return 1;
    if (!a.ptr || !b.ptr) return 0;
    return memcmp(a.ptr, b.ptr, a.len) == 0;
}

int kiko_str_startswith(kiko_str a, kiko_str prefix)
{
    if (prefix.len > a.len) return 0;
    if (prefix.len == 0) return 1;
    if (!a.ptr || !prefix.ptr) return 0;
    return memcmp(a.ptr, prefix.ptr, prefix.len) == 0;
}

int kiko_str_eq_c(kiko_str a, const char *s)
{
    if (!s) return a.len == 0 && a.ptr == NULL;
    return kiko_str_eq(a, kiko_str_c(s));
}
