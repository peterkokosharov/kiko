/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * posix.h - small POSIX helpers (signals, private files, rss). Stub header (L3).
 */
#ifndef KIKO_POSIX_H
#define KIKO_POSIX_H

#include <stddef.h>

long kiko_posix_rss_bytes(void);

/* Make an existing path private (0600 file / 0700 dir). Returns 0 on success. */
int kiko_posix_make_private(const char *path, int is_dir);

/* Atomically-ish write private file (0600). Returns 0 on success. */
int kiko_posix_write_private(const char *path, const void *data, size_t len);

/* Install SIGTERM/SIGINT handlers that set a volatile sig_atomic_t flag. */
void kiko_posix_install_signal_handlers(volatile int *stop_flag);

#endif
