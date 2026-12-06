/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * retry.h - retry policy/backoff/Retry-After (kikolib.retry sibling).
 */
#ifndef KIKO_RETRY_H
#define KIKO_RETRY_H

#include <stdint.h>

typedef struct {
    uint32_t attempts;       /* total tries including first; 0 = default 5 */
    uint32_t base_delay_ms;  /* 0 = 1000 */
    uint32_t max_delay_ms;   /* 0 = 20000 */
    uint32_t budget_ms;      /* 0 = 90000 */
    int jitter;              /* 1 = full jitter */
} kiko_retry_policy;

/* Parse Retry-After value (delta-seconds). Returns seconds >=0, or -1 if invalid. */
double kiko_retry_parse_after_seconds(const char *value);

/* Compute backoff delay in ms for attempt_index (0-based wait after first failure). */
uint32_t kiko_retry_delay_ms(const kiko_retry_policy *p, uint32_t attempt_index);

/* Return 1 if HTTP status should be retried (408/429/5xx). */
int kiko_retry_should_retry_status(int status);

/* Return 1 if elapsed_ms exceeds or equals budget_ms. */
int kiko_retry_budget_exceeded(uint32_t elapsed_ms, uint32_t budget_ms);

/* Decide whether to retry.
 * attempt_index: 0-based failed attempt index (0 = first try failed).
 * retry_after_seconds: parsed Retry-After seconds, or <0 if none.
 * elapsed_ms: elapsed time since operation start.
 * Returns 1 and writes delay to out_delay_ms when retry is allowed; else 0. */
int kiko_retry_next_delay_ms(const kiko_retry_policy *p, uint32_t attempt_index,
                             double retry_after_seconds, uint32_t elapsed_ms,
                             uint32_t *out_delay_ms);

#endif
