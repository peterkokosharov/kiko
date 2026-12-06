/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * Minimal blocking HTTP/1.1 client over TCP (no TLS). For local/dev and http:// upstreams.
 */
#ifndef KIKO_HTTP_CLIENT_H
#define KIKO_HTTP_CLIENT_H

#include <stddef.h>
#include "kiko/buf.h"

/* POST body to http://host:port/path. Returns HTTP status code, or -1 on error.
 * Response body (if any) is appended to resp_body. */
int kiko_http_post(const char *host, int port, const char *path,
                   const char *content_type, const char *body, size_t body_len,
                   kiko_buf *resp_body, int timeout_ms);

#endif
