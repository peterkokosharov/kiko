/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 *
 * retry.h - retry policy/backoff/Retry-After. Stub header (L6).
 */
#ifndef KIKO_RETRY_H
#define KIKO_RETRY_H

#include <stdint.h>

typedef struct {
    uint32_t attempts;
    uint32_t base_delay_ms;
    uint32_t max_delay_ms;
    uint32_t budget_ms;
    int jitter; /* 1=full jitter */
} kiko_retry_policy;

#endif
