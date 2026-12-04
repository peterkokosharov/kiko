/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 *
 * sse.h - SSE encode/parser (WHATWG-style, kikolib.sse sibling).
 */
#ifndef KIKO_SSE_H
#define KIKO_SSE_H

#include <stddef.h>
#include "kiko/buf.h"

typedef struct {
    char *event;      /* owned, may be NULL */
    char *data;       /* owned, may be NULL */
    char *id;         /* owned, may be NULL */
} kiko_sse_event;

void kiko_sse_event_free(kiko_sse_event *ev);

/* Encode one event into out. Returns 0 on success, -1 on error/cap. */
int kiko_sse_encode(kiko_buf *out, const char *event, const char *data, const char *id);

/* Encode a keep-alive ping comment. */
int kiko_sse_ping(kiko_buf *out);

#endif
