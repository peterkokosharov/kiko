/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * log.h - tiny stderr logger with levels.
 */
#ifndef KIKO_LOG_H
#define KIKO_LOG_H

typedef enum {
    KIKO_LOG_ERROR = 0,
    KIKO_LOG_WARN  = 1,
    KIKO_LOG_INFO  = 2,
    KIKO_LOG_DEBUG = 3
} kiko_log_level;

void kiko_log_set_level(kiko_log_level level);
kiko_log_level kiko_log_get_level(void);
void kiko_logf(kiko_log_level level, const char *fmt, ...);

#endif
