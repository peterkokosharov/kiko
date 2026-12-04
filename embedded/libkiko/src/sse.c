/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 *
 * sse.c - SSE encode/parser (minimal, WHATWG-inspired).
 */

#include "kiko/sse.h"

#include <stdlib.h>
#include <string.h>

void kiko_sse_event_free(kiko_sse_event *ev)
{
    if (!ev) return;
    free(ev->event);
    free(ev->data);
    free(ev->id);
    ev->event = NULL;
    ev->data = NULL;
    ev->id = NULL;
}

static int append_field(kiko_buf *out, const char *name, const char *value)
{
    const char *line = value;
    const char *nl;

    if (!value) return 0;
    while (1) {
        nl = strchr(line, '\n');
        if (nl) {
            if (kiko_buf_append_str(out, name) != 0) return -1;
            if (kiko_buf_append_str(out, ": ") != 0) return -1;
            if (kiko_buf_append(out, line, (size_t)(nl - line)) != 0) return -1;
            if (kiko_buf_append_str(out, "\n") != 0) return -1;
            line = nl + 1;
        } else {
            if (kiko_buf_append_str(out, name) != 0) return -1;
            if (kiko_buf_append_str(out, ": ") != 0) return -1;
            if (kiko_buf_append_str(out, line) != 0) return -1;
            if (kiko_buf_append_str(out, "\n") != 0) return -1;
            break;
        }
    }
    return 0;
}

int kiko_sse_encode(kiko_buf *out, const char *event, const char *data, const char *id)
{
    if (!out) return -1;
    if (event && event[0]) {
        if (append_field(out, "event", event) != 0) return -1;
    }
    if (id && id[0]) {
        if (append_field(out, "id", id) != 0) return -1;
    }
    if (data) {
        if (append_field(out, "data", data) != 0) return -1;
    } else {
        if (kiko_buf_append_str(out, "data: \n") != 0) return -1;
    }
    if (kiko_buf_append_str(out, "\n") != 0) return -1;
    return 0;
}

int kiko_sse_ping(kiko_buf *out)
{
    if (!out) return -1;
    return kiko_buf_append_str(out, ": ping\n\n");
}
