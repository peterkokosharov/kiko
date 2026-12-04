/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 *
 * retry.c - retry policy helpers.
 */

#include "kiko/retry.h"

#include <ctype.h>
#include <stdlib.h>
#include <string.h>

static void policy_defaults(const kiko_retry_policy *in, kiko_retry_policy *out)
{
    *out = *in;
    if (out->attempts == 0) out->attempts = 5;
    if (out->base_delay_ms == 0) out->base_delay_ms = 1000;
    if (out->max_delay_ms == 0) out->max_delay_ms = 20000;
    if (out->budget_ms == 0) out->budget_ms = 90000;
}

double kiko_retry_parse_after_seconds(const char *value)
{
    char *end = NULL;
    double v;
    const char *s = value;
    if (!s) return -1;
    while (*s && isspace((unsigned char)*s)) s++;
    if (*s == '\0') return -1;
    v = strtod(s, &end);
    if (end == s) return -1;
    while (*end && isspace((unsigned char)*end)) end++;
    if (*end != '\0') return -1;
    return v;
}

uint32_t kiko_retry_delay_ms(const kiko_retry_policy *p, uint32_t attempt_index)
{
    kiko_retry_policy pol;
    uint64_t delay;
    uint32_t i;

    if (!p) return 0;
    policy_defaults(p, &pol);
    delay = pol.base_delay_ms;
    for (i = 0; i < attempt_index; i++) {
        delay *= 2;
        if (delay >= pol.max_delay_ms) {
            delay = pol.max_delay_ms;
            break;
        }
    }
    if (delay > pol.max_delay_ms) delay = pol.max_delay_ms;
    if (pol.jitter) {
        /* simple deterministic-free fallback: no rand() state here; caller can add jitter later */
        /* keep half for now to avoid 0 */
        return (uint32_t)(delay / 2);
    }
    return (uint32_t)delay;
}

int kiko_retry_should_retry_status(int status)
{
    if (status == 408 || status == 429) return 1;
    if (status >= 500 && status <= 599) return 1;
    return 0;
}

int kiko_retry_budget_exceeded(uint32_t elapsed_ms, uint32_t budget_ms)
{
    if (budget_ms == 0) return 0;
    return elapsed_ms >= budget_ms;
}
