/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 *
 * posix.c - small POSIX helpers.
 */

#include "kiko/posix.h"

#include <stdio.h>
#include <string.h>

long kiko_posix_rss_bytes(void)
{
    FILE *f = fopen("/proc/self/status", "r");
    char line[256];
    long kb = -1;
    if (!f) return -1;
    while (fgets(line, sizeof(line), f)) {
        if (strncmp(line, "VmRSS:", 6) == 0) {
            if (sscanf(line + 6, "%ld", &kb) == 1) {
                fclose(f);
                return kb * 1024;
            }
        }
    }
    fclose(f);
    return -1;
}
