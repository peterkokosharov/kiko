#define _GNU_SOURCE
/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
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
