#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 */

#include "kiko/http1.h"

#include <ctype.h>
#include <stdlib.h>
#include <string.h>

int kiko_http1_parse_status_code(const char *line)
{
    const char *p;
    char *end = NULL;
    long code;
    if (!line) return -1;
    if (strncmp(line, "HTTP/1.", 7) != 0) return -1;
    p = strchr(line, ' ');
    if (!p) return -1;
    while (*p == ' ') p++;
    code = strtol(p, &end, 10);
    if (end == p || code < 100 || code > 999) return -1;
    return (int)code;
}

int kiko_http1_header_is(const char *line, const char *name)
{
    size_t n;
    if (!line || !name) return 0;
    n = strlen(name);
    if (strncasecmp(line, name, n) != 0) return 0;
    return line[n] == ':';
}

char *kiko_http1_header_value(char *line, const char *name)
{
    size_t n;
    char *v;
    char *e;
    if (!kiko_http1_header_is(line, name)) return NULL;
    n = strlen(name);
    v = line + n + 1;
    while (*v == ' ' || *v == '\t') v++;
    e = v + strlen(v);
    while (e > v && (e[-1] == '\r' || e[-1] == '\n' || e[-1] == ' ' || e[-1] == '\t')) e--;
    *e = '\0';
    return v;
}

int kiko_http1_parse_content_length(const char *value, size_t *out)
{
    char *end = NULL;
    unsigned long long v;
    if (!value || !out) return -1;
    while (*value == ' ' || *value == '\t') value++;
    if (*value < '0' || *value > '9') return -1;
    v = strtoull(value, &end, 10);
    if (end == value) return -1;
    while (*end == ' ' || *end == '\t' || *end == '\r' || *end == '\n') end++;
    if (*end != '\0') return -1;
    *out = (size_t)v;
    return 0;
}

int kiko_http1_parse_request_line(const char *line, char *method, size_t method_cap, char *path, size_t path_cap)
{
    const char *sp1;
    const char *sp2;
    size_t mlen, plen;
    if (!line || !method || !path || method_cap == 0 || path_cap == 0) return -1;
    sp1 = strchr(line, ' ');
    if (!sp1) return -1;
    sp2 = strchr(sp1 + 1, ' ');
    if (!sp2) return -1;
    if (strncmp(sp2 + 1, "HTTP/1.", 7) != 0) return -1;
    mlen = (size_t)(sp1 - line);
    plen = (size_t)(sp2 - (sp1 + 1));
    if (mlen == 0 || plen == 0 || mlen + 1 > method_cap || plen + 1 > path_cap) return -1;
    memcpy(method, line, mlen); method[mlen] = '\0';
    memcpy(path, sp1 + 1, plen); path[plen] = '\0';
    return 0;
}

int kiko_http1_parse_url(const char *url, char *scheme, size_t scheme_cap,
                         char *host, size_t host_cap, int *port,
                         char *path, size_t path_cap)
{
    const char *p, *hostp, *slash, *colon;
    size_t hlen;
    int default_port;

    if (!url || !scheme || !host || !port || !path) return -1;
    if (strncmp(url, "https://", 8) == 0) { default_port = 443; p = url + 8; }
    else if (strncmp(url, "http://", 7) == 0) { default_port = 80; p = url + 7; }
    else return -1;

    slash = strchr(p, '/');
    hostp = p;
    if (slash) hlen = (size_t)(slash - p);
    else hlen = strlen(p);
    if (hlen == 0) return -1;

    colon = memchr(hostp, ':', hlen);
    if (colon) {
        char *end = NULL;
        long prt;
        size_t host_only = (size_t)(colon - hostp);
        if (host_only == 0) return -1;
        prt = strtol(colon + 1, &end, 10);
        if (end != hostp + hlen || prt <= 0 || prt > 65535) return -1;
        *port = (int)prt;
        hlen = host_only;
    } else {
        *port = default_port;
    }

    if (strncmp(url, "https://", 8) == 0) {
        if (scheme_cap < 6) return -1;
        strcpy(scheme, "https");
    } else {
        if (scheme_cap < 5) return -1;
        strcpy(scheme, "http");
    }
    if (hlen + 1 > host_cap) return -1;
    memcpy(host, hostp, hlen); host[hlen] = '\0';

    if (!slash || slash[0] == '\0') {
        if (path_cap < 2) return -1;
        strcpy(path, "/");
    } else {
        size_t plen = strlen(slash);
        if (plen + 1 > path_cap) return -1;
        memcpy(path, slash, plen + 1);
    }
    return 0;
}

int kiko_http1_format_response(kiko_buf *out, int status, const char *reason,
                               const char *content_type, const void *body, size_t body_len)
{
    if (!out || !reason || !content_type) return -1;
    if (kiko_buf_printf(out, "HTTP/1.1 %d %s\r\nContent-Type: %s\r\nContent-Length: %zu\r\nConnection: close\r\n\r\n",
                        status, reason, content_type, body_len) != 0) return -1;
    if (body_len > 0 && body) {
        if (kiko_buf_append(out, body, body_len) != 0) return -1;
    }
    return 0;
}

int kiko_http1_parse_u64(const char *value, unsigned long long *out)
{
    char *end = NULL;
    unsigned long long v;
    if (!value || !out) return -1;
    while (*value == ' ' || *value == '\t') value++;
    if (*value < '0' || *value > '9') return -1;
    v = strtoull(value, &end, 10);
    if (end == value) return -1;
    while (*end == ' ' || *end == '\t' || *end == '\r' || *end == '\n') end++;
    if (*end != '\0') return -1;
    *out = v;
    return 0;
}

int kiko_http1_header_end(const char *buf, size_t len, size_t *body_off)
{
    size_t i;
    if (!buf || !body_off) return -1;
    for (i = 0; i + 3 < len; i++) {
        if (buf[i] == '\r' && buf[i+1] == '\n' && buf[i+2] == '\r' && buf[i+3] == '\n') {
            *body_off = i + 4;
            return 0;
        }
    }
    for (i = 0; i + 1 < len; i++) {
        if (buf[i] == '\n' && buf[i+1] == '\n') {
            *body_off = i + 2;
            return 0;
        }
    }
    return -1;
}
