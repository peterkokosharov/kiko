/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 */

#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif

#include "kiko/http_client.h"
#include "kiko/http1.h"

#include <arpa/inet.h>
#include <errno.h>
#include <netdb.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

static int set_timeout(int fd, int timeout_ms)
{
    struct timeval tv;
    if (timeout_ms <= 0) return 0;
    tv.tv_sec = timeout_ms / 1000;
    tv.tv_usec = (timeout_ms % 1000) * 1000;
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
    return 0;
}

static int connect_host(const char *host, int port, int timeout_ms)
{
    char portstr[16];
    struct addrinfo hints, *res = NULL, *rp;
    int fd = -1;
    snprintf(portstr, sizeof(portstr), "%d", port);
    memset(&hints, 0, sizeof(hints));
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_family = AF_UNSPEC;
    if (getaddrinfo(host, portstr, &hints, &res) != 0) return -1;
    for (rp = res; rp; rp = rp->ai_next) {
        fd = socket(rp->ai_family, rp->ai_socktype, rp->ai_protocol);
        if (fd < 0) continue;
        set_timeout(fd, timeout_ms);
        if (connect(fd, rp->ai_addr, rp->ai_addrlen) == 0) break;
        close(fd);
        fd = -1;
    }
    freeaddrinfo(res);
    return fd;
}

int kiko_http_post(const char *host, int port, const char *path,
                   const char *content_type, const char *body, size_t body_len,
                   kiko_buf *resp_body, int timeout_ms)
{
    int fd;
    char req[2048];
    int n;
    char buf[4096];
    ssize_t r;
    size_t header_end = 0;
    int status = -1;
    size_t content_len = 0;
    int have_len = 0;

    if (!host || !path || !content_type || !resp_body) return -1;
    if (!body) { body = ""; body_len = 0; }

    fd = connect_host(host, port, timeout_ms);
    if (fd < 0) return -1;

    n = snprintf(req, sizeof(req),
                 "POST %s HTTP/1.1\r\nHost: %s\r\nContent-Type: %s\r\nContent-Length: %zu\r\nConnection: close\r\n\r\n",
                 path, host, content_type, body_len);
    if (n <= 0 || (size_t)n >= sizeof(req)) { close(fd); return -1; }
    if (write(fd, req, (size_t)n) != n) { close(fd); return -1; }
    if (body_len > 0 && write(fd, body, body_len) != (ssize_t)body_len) { close(fd); return -1; }

    while ((r = read(fd, buf, sizeof(buf))) > 0) {
        if (kiko_buf_append(resp_body, buf, (size_t)r) != 0) { close(fd); return -1; }
        if (status < 0 && kiko_http1_header_end(resp_body->data, resp_body->len, &header_end) == 0) {
            status = kiko_http1_parse_status_code(resp_body->data);
            /* parse content-length */
            {
                const char *p = resp_body->data;
                const char *end = resp_body->data + header_end;
                while (p < end) {
                    const char *eol = memmem(p, (size_t)(end - p), "\r\n", 2);
                    size_t ll = eol ? (size_t)(eol - p) : (size_t)(end - p);
                    if (ll == 0) break;
                    if (ll > 15 && strncasecmp(p, "Content-Length:", 15) == 0) {
                        const char *v = p + 15; while (*v == ' ' || *v=='\t') v++;
                        content_len = (size_t)strtoull(v, NULL, 10);
                        have_len = 1;
                    }
                    if (!eol) break;
                    p = eol + 2;
                }
            }
            if (have_len) {
                size_t need = header_end + content_len;
                if (resp_body->len >= need) break;
            }
        } else if (status >= 0 && have_len) {
            size_t need = header_end + content_len;
            if (resp_body->len >= need) break;
        }
        if (resp_body->len > 1024 * 1024) break; /* safety cap */
    }
    close(fd);

    if (status < 0) return -1;
    /* keep only body in resp_body */
    if (header_end > 0 && header_end <= resp_body->len) {
        size_t blen = resp_body->len - header_end;
        memmove(resp_body->data, resp_body->data + header_end, blen);
        resp_body->len = blen;
        resp_body->data[resp_body->len] = '\0';
    }
    return status;
}
