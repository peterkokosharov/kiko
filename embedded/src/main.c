/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * kiko-wrt - minimal placeholder binary (proxy TODO).
 */

#include <stdio.h>
#include <string.h>

#include "kiko/log.h"

static void usage(void)
{
    puts("kiko-wrt (embedded) - placeholder\n"
         "Usage:\n"
         "  kiko-wrt --help\n"
         "  kiko-wrt --version\n"
         "\n"
         "Proxy server not implemented yet (Phase 2). libkiko is built and tested separately.");
}

int main(int argc, char **argv)
{
    if (argc <= 1 || (argc == 2 && strcmp(argv[1], "--help") == 0)) {
        usage();
        return 0;
    }
    if (argc == 2 && strcmp(argv[1], "--version") == 0) {
        puts("kiko-wrt 0.0.1-dev");
        return 0;
    }
    kiko_logf(KIKO_LOG_ERROR, "proxy server not implemented yet (use --help)");
    return 2;
}
