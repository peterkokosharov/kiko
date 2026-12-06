/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * http1.h - tiny HTTP/1.1 parsing helpers (no deps).
 */
#ifndef KIKO_HTTP1_H
#define KIKO_HTTP1_H

#include <stddef.h>
#include "kiko/buf.h"

/* Parse status line like "HTTP/1.1 200 OK". Returns status code or -1. */
int kiko_http1_parse_status_code(const char *line);

/* Case-insensitive header name match; returns 1 if header line starts with name and ':'. */
int kiko_http1_header_is(const char *line, const char *name);

/* Return pointer to header value (after ':' and optional spaces) within line, or NULL.
 * Writes NUL at end of value (trims trailing CR/LF/spaces) by modifying line. */
char *kiko_http1_header_value(char *line, const char *name);

/* Parse decimal Content-Length value. Returns 0 on success, -1 on invalid. */
int kiko_http1_parse_content_length(const char *value, size_t *out);

/* Parse request line "METHOD /path HTTP/1.1". Copies method/path into buffers.
 * Returns 0 on success, -1 on invalid/truncation. */
int kiko_http1_parse_request_line(const char *line, char *method, size_t method_cap, char *path, size_t path_cap);

/* Parse http(s) URL into parts. path gets "/" when absent.
 * Returns 0 on success, -1 on invalid/truncation. */
int kiko_http1_parse_url(const char *url, char *scheme, size_t scheme_cap,
                         char *host, size_t host_cap, int *port,
                         char *path, size_t path_cap);

/* Format a minimal HTTP/1.1 response into out (body is raw bytes). */
int kiko_http1_format_response(kiko_buf *out, int status, const char *reason,
                               const char *content_type, const void *body, size_t body_len);

/* Parse unsigned integer from text (decimal). Returns 0 on success. */
int kiko_http1_parse_u64(const char *value, unsigned long long *out);

/* Find end of HTTP headers. Returns offset to start of body, or -1 if not found. */
int kiko_http1_header_end(const char *buf, size_t len, size_t *body_off);

#endif
