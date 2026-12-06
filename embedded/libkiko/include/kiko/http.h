/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * http.h - upstream HTTP client (libuclient/ustream). Stub header (L7/L8/L9).
 */
#ifndef KIKO_HTTP_H
#define KIKO_HTTP_H

#include <stddef.h>

typedef enum {
    KIKO_HTTP_OK = 0,
    KIKO_HTTP_ERR_CONNECT = -1,
    KIKO_HTTP_ERR_TLS = -2,
    KIKO_HTTP_ERR_TIMEOUT = -3,
    KIKO_HTTP_ERR_LOST = -4,
    KIKO_HTTP_ERR_PROTO = -5
} kiko_http_err;

#endif
