/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 *
 * keystore.c - secret lookup (env first, then 0600 file).
 */

#define _GNU_SOURCE
#include "kiko/keystore.h"

#include <fcntl.h>
#include <sys/types.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static char *xstrdup(const char *s)
{
    size_t n;
    char *p;
    if (!s) return NULL;
    n = strlen(s);
    p = (char *)malloc(n + 1);
    if (!p) return NULL;
    memcpy(p, s, n + 1);
    return p;
}

char *kiko_keystore_get_secret_file(const char *path)
{
    struct stat st;
    int fd;
    char *buf;
    ssize_t n;
    size_t len;

    if (!path) return NULL;
    if (lstat(path, &st) != 0) return NULL;
    if (!S_ISREG(st.st_mode)) return NULL;
    if ((st.st_mode & 077) != 0) return NULL; /* group/other must not read */
    fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return NULL;
    if (fstat(fd, &st) != 0) { close(fd); return NULL; }
    if (!S_ISREG(st.st_mode)) { close(fd); return NULL; }
    if ((st.st_mode & 077) != 0) { close(fd); return NULL; }
    if (st.st_size < 0 || st.st_size > 1024 * 1024) { close(fd); return NULL; }
    len = (size_t)st.st_size;
    buf = (char *)malloc(len + 1);
    if (!buf) { close(fd); return NULL; }
    n = read(fd, buf, len);
    close(fd);
    if (n < 0) { free(buf); return NULL; }
    buf[n] = '\0';
    /* trim trailing newline */
    while (n > 0 && (buf[n - 1] == '\n' || buf[n - 1] == '\r')) { buf[n - 1] = '\0'; n--; }
    return buf;
}

char *kiko_keystore_get_secret(const char *name)
{
    const char *v;
    if (!name || !name[0]) return NULL;
    v = getenv(name);
    if (v && v[0]) return xstrdup(v);
    return NULL;
}
