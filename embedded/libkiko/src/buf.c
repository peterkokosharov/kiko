/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * buf.c - growable byte buffer with a hard cap.
 */

#include "kiko/buf.h"

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void kiko_buf_init(kiko_buf *b, size_t max)
{
    if (!b) return;
    b->data = NULL;
    b->len = 0;
    b->cap = 0;
    b->max = max;
}

static int buf_reserve(kiko_buf *b, size_t need_total)
{
    size_t new_cap;
    char *p;

    if (need_total > b->cap) {
        new_cap = b->cap ? b->cap * 2 : 64;
        if (new_cap < need_total) new_cap = need_total;
        if (new_cap > b->max + 1) new_cap = b->max + 1;
        if (new_cap < need_total) return -1;
        p = (char *)realloc(b->data, new_cap);
        if (!p) return -1;
        b->data = p;
        b->cap = new_cap;
    }
    return 0;
}

int kiko_buf_append(kiko_buf *b, const void *data, size_t len)
{
    size_t need;

    if (!b) return -1;
    if (len == 0) return 0;
    if (!data) return -1;
    if (len > b->max || b->len > b->max - len) return -1;

    need = b->len + len + 1; /* +NUL */
    if (buf_reserve(b, need) != 0) return -1;

    memcpy(b->data + b->len, data, len);
    b->len += len;
    b->data[b->len] = '\0';
    return 0;
}

int kiko_buf_append_str(kiko_buf *b, const char *s)
{
    if (!s) return -1;
    return kiko_buf_append(b, s, strlen(s));
}

int kiko_buf_printf(kiko_buf *b, const char *fmt, ...)
{
    va_list ap;
    va_list ap2;
    int n;
    size_t need;

    if (!b || !fmt) return -1;
    va_start(ap, fmt);
    va_copy(ap2, ap);
    n = vsnprintf(NULL, 0, fmt, ap);
    va_end(ap);
    if (n < 0) {
        va_end(ap2);
        return -1;
    }
    if ((size_t)n > b->max || b->len > b->max - (size_t)n) {
        va_end(ap2);
        return -1;
    }
    need = b->len + (size_t)n + 1;
    if (buf_reserve(b, need) != 0) {
        va_end(ap2);
        return -1;
    }
    vsnprintf(b->data + b->len, (size_t)n + 1, fmt, ap2);
    va_end(ap2);
    b->len += (size_t)n;
    return 0;
}

void kiko_buf_reset(kiko_buf *b)
{
    if (!b) return;
    b->len = 0;
    if (b->data && b->cap > 0) b->data[0] = '\0';
}

void kiko_buf_free(kiko_buf *b)
{
    if (!b) return;
    free(b->data);
    b->data = NULL;
    b->len = 0;
    b->cap = 0;
    b->max = 0;
}
