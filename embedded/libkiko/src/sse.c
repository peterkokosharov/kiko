/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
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

static char *xstrdup(const char *s)
{
    size_t n;
    char *p;
    if (!s) return NULL;
    n = strlen(s);
    p = (char *)malloc(n + 1);
    if (!p) return NULL;
    memcpy(p, s, n + 1);
    return p;
}

void kiko_sse_parser_init(kiko_sse_parser *p)
{
    if (!p) return;
    memset(p, 0, sizeof(*p));
}

static void parser_clear(kiko_sse_parser *p)
{
    free(p->event); p->event = NULL;
    free(p->data); p->data = NULL; p->data_len = 0; p->data_cap = 0;
    free(p->id); p->id = NULL;
    p->has_event = 0; p->has_data = 0; p->has_id = 0;
}

void kiko_sse_parser_free(kiko_sse_parser *p)
{
    if (!p) return;
    parser_clear(p);
}

static int data_append(kiko_sse_parser *p, const char *s, size_t len)
{
    size_t need = p->data_len + len + 1;
    char *n;
    if (need > p->data_cap) {
        size_t cap = p->data_cap ? p->data_cap * 2 : 64;
        if (cap < need) cap = need;
        n = (char *)realloc(p->data, cap);
        if (!n) return -1;
        p->data = n;
        p->data_cap = cap;
    }
    memcpy(p->data + p->data_len, s, len);
    p->data_len += len;
    p->data[p->data_len] = '\0';
    return 0;
}

static int emit_event(kiko_sse_parser *p, kiko_sse_event *ev)
{
    if (!p->has_data && !p->has_event && !p->has_id) return 0;
    memset(ev, 0, sizeof(*ev));
    if (p->has_event) ev->event = xstrdup(p->event ? p->event : "");
    if (p->has_id) ev->id = xstrdup(p->id ? p->id : "");
    if (p->has_data) {
        ev->data = xstrdup(p->data ? p->data : "");
    } else {
        ev->data = xstrdup("");
    }
    parser_clear(p);
    if (!ev->data) { kiko_sse_event_free(ev); return -1; }
    return 1;
}

int kiko_sse_parser_feed(kiko_sse_parser *p, const char *line, kiko_sse_event *ev)
{
    const char *field = line;
    const char *value = "";
    const char *colon;
    size_t flen;

    if (!p || !line || !ev) return -1;
    if (line[0] == '\0') {
        return emit_event(p, ev);
    }
    if (line[0] == ':') return 0; /* comment */

    colon = strchr(line, ':');
    if (colon) {
        flen = (size_t)(colon - line);
        value = colon + 1;
        if (*value == ' ') value++;
    } else {
        flen = strlen(line);
        value = "";
    }

    if (flen == 5 && strncmp(field, "event", 5) == 0) {
        free(p->event); p->event = xstrdup(value); p->has_event = 1; return p->event ? 0 : -1;
    }
    if (flen == 4 && strncmp(field, "data", 4) == 0) {
        if (p->has_data) { if (data_append(p, "\n", 1) != 0) return -1; }
        if (data_append(p, value, strlen(value)) != 0) return -1;
        p->has_data = 1;
        return 0;
    }
    if (flen == 2 && strncmp(field, "id", 2) == 0) {
        /* ignore id with NUL (not possible in C string) */
        free(p->id); p->id = xstrdup(value); p->has_id = 1; return p->id ? 0 : -1;
    }
    /* retry and unknown fields ignored */
    return 0;
}

static int parse_next_line(const char *buf, size_t len, size_t *line_len, size_t *next)
{
    size_t i;
    for (i = 0; i < len; i++) {
        if (buf[i] == '\n') {
            *line_len = i;
            *next = i + 1;
            if (*line_len > 0 && buf[*line_len - 1] == '\r') (*line_len)--;
            return 1;
        }
    }
    return 0;
}

int kiko_sse_parse_next(const char *buf, size_t len, kiko_sse_event *ev, size_t *consumed)
{
    kiko_sse_parser p;
    size_t off = 0;
    int r;

    if (!buf || !ev || !consumed) return -1;
    *consumed = 0;
    memset(ev, 0, sizeof(*ev));
    kiko_sse_parser_init(&p);

    while (off < len) {
        size_t line_len = 0, next = 0;
        char tmp[4096];
        if (!parse_next_line(buf + off, len - off, &line_len, &next)) {
            kiko_sse_parser_free(&p);
            return 0; /* need more */
        }
        if (line_len >= sizeof(tmp)) { kiko_sse_parser_free(&p); return -1; }
        memcpy(tmp, buf + off, line_len);
        tmp[line_len] = '\0';
        r = kiko_sse_parser_feed(&p, tmp, ev);
        off += next;
        if (r == 1) {
            *consumed = off;
            kiko_sse_parser_free(&p);
            return 1;
        }
        if (r < 0) {
            kiko_sse_parser_free(&p);
            return -1;
        }
    }
    kiko_sse_parser_free(&p);
    return 0;
}

int kiko_sse_event_is_done(const kiko_sse_event *ev)
{
    if (!ev || !ev->data) return 0;
    return strcmp(ev->data, "[DONE]") == 0;
}
