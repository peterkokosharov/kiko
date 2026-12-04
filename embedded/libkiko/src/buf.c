/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 *
 * buf.c - growable byte buffer with a hard cap.
 */

#include "kiko/buf.h"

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

int kiko_buf_append(kiko_buf *b, const void *data, size_t len)
{
    size_t need;
    size_t new_cap;
    char *p;

    if (!b) return -1;
    if (len == 0) return 0;
    if (!data) return -1;
    if (len > b->max || b->len > b->max - len) return -1;

    need = b->len + len + 1; /* +NUL */
    if (need > b->cap) {
        new_cap = b->cap ? b->cap * 2 : 64;
        if (new_cap < need) new_cap = need;
        if (new_cap > b->max + 1) new_cap = b->max + 1;
        if (new_cap < need) return -1;
        p = (char *)realloc(b->data, new_cap);
        if (!p) return -1;
        b->data = p;
        b->cap = new_cap;
    }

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
