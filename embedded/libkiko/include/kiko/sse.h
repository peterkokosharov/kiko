/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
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

typedef struct {
    char *event;
    char *data;
    size_t data_len;
    size_t data_cap;
    char *id;
    int has_event;
    int has_data;
    int has_id;
} kiko_sse_parser;

void kiko_sse_parser_init(kiko_sse_parser *p);
void kiko_sse_parser_free(kiko_sse_parser *p);
/* Feed one line (without trailing CR/LF). Returns 1 if an event is ready (filled in ev),
 * 0 if no event yet, -1 on error. ev is owned by caller and must be freed with kiko_sse_event_free. */
int kiko_sse_parser_feed(kiko_sse_parser *p, const char *line, kiko_sse_event *ev);

/* Parse next SSE event from raw buffer [buf, len).
 * Returns: 1 = event parsed into ev and *consumed set to bytes consumed,
 *          0 = need more data, -1 = parse error.
 * Handles LF and CRLF line endings. */
int kiko_sse_parse_next(const char *buf, size_t len, kiko_sse_event *ev, size_t *consumed);

/* Return 1 if event data is "[DONE]". */
int kiko_sse_event_is_done(const kiko_sse_event *ev);

#endif
