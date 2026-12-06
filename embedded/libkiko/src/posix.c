/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * posix.c - small POSIX helpers.
 */

#define _GNU_SOURCE
#include "kiko/posix.h"

#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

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

int kiko_posix_make_private(const char *path, int is_dir)
{
    mode_t mode = is_dir ? 0700 : 0600;
    if (!path) return -1;
    if (chmod(path, mode) != 0) return -1;
    return 0;
}

int kiko_posix_write_private(const char *path, const void *data, size_t len)
{
    int fd;
    ssize_t n;
    mode_t old;

    if (!path) return -1;
    old = umask(077);
    fd = open(path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
    umask(old);
    if (fd < 0) return -1;
    if (len > 0) {
        n = write(fd, data, len);
        if (n < 0 || (size_t)n != len) { close(fd); unlink(path); return -1; }
    }
    if (close(fd) != 0) { unlink(path); return -1; }
    if (chmod(path, 0600) != 0) return -1;
    return 0;
}

static volatile int *g_stop_flag = NULL;

static void on_stop(int sig)
{
    (void)sig;
    if (g_stop_flag) *g_stop_flag = 1;
}

void kiko_posix_install_signal_handlers(volatile int *stop_flag)
{
    struct sigaction sa;
    g_stop_flag = stop_flag;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = on_stop;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = 0;
    sigaction(SIGTERM, &sa, NULL);
    sigaction(SIGINT, &sa, NULL);
}
