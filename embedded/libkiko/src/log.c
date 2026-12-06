/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 */

#include "kiko/log.h"

#include <stdarg.h>
#include <stdio.h>

static kiko_log_level g_level = KIKO_LOG_INFO;

void kiko_log_set_level(kiko_log_level level) { g_level = level; }
kiko_log_level kiko_log_get_level(void) { return g_level; }

void kiko_logf(kiko_log_level level, const char *fmt, ...)
{
    va_list ap;
    const char *name = "info";
    if (level > g_level) return;
    switch (level) {
    case KIKO_LOG_ERROR: name = "error"; break;
    case KIKO_LOG_WARN:  name = "warn"; break;
    case KIKO_LOG_INFO:  name = "info"; break;
    case KIKO_LOG_DEBUG: name = "debug"; break;
    }
    fprintf(stderr, "kiko[%s]: ", name);
    va_start(ap, fmt);
    vfprintf(stderr, fmt, ap);
    va_end(ap);
    fputc('\n', stderr);
}
