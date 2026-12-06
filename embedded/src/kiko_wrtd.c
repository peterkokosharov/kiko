/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * kiko-wrt minimal HTTP server (OpenWrt uloop/ustream skeleton).
 * Routes: GET /health, GET /v1/models. Proxy routes TODO.
 */

#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>
#include <unistd.h>

#include <libubox/uloop.h>
#include <libubox/usock.h>
#include <libubox/ustream.h>

#include "kiko/buf.h"
#include "kiko/http1.h"
#include "kiko/http_client.h"

struct client {
    struct ustream_fd sfd;
    char in[4096];
    size_t in_len;
    int replied;
};

static struct uloop_fd g_listen;

struct stream_ctx { struct client *c; int sent_headers; };

static int stream_chunk_cb(void *ud, const char *data, size_t len)
{
    struct stream_ctx *x = (struct stream_ctx *)ud;
    if (!x->sent_headers) {
        const char *hdr = "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n";
        ustream_write(&x->c->sfd.stream, hdr, strlen(hdr), false);
        x->sent_headers = 1;
    }
    ustream_write(&x->c->sfd.stream, data, (int)len, false);
    return 0;
}

static void client_close(struct ustream *s)
{
    struct client *c = container_of(s, struct client, sfd.stream);
    ustream_free(s);
    close(c->sfd.fd.fd);
    free(c);
}

static void client_notify_write(struct ustream *s, int bytes)
{
    (void)bytes;
    if (s->write_error || ustream_write_pending(s) == 0)
        client_close(s);
}

static void client_notify_state(struct ustream *s)
{
    if (s->write_error || s->eof)
        client_close(s);
}

static void send_response(struct client *c, int status, const char *reason,
                          const char *ctype, const char *body)
{
    kiko_buf b;
    kiko_buf_init(&b, 64 * 1024);
    if (kiko_http1_format_response(&b, status, reason, ctype, body, body ? strlen(body) : 0) == 0) {
        ustream_write(&c->sfd.stream, b.data, (int)b.len, false);
        c->replied = 1;
    }
    kiko_buf_free(&b);
}

static const char *find_header_value(const char *buf, size_t len, const char *name, char *out, size_t out_cap)
{
    const char *p = buf;
    const char *end = buf + len;
    size_t n = strlen(name);
    while (p < end) {
        const char *eol = memmem(p, (size_t)(end - p), "\r\n", 2);
        size_t ll = eol ? (size_t)(eol - p) : (size_t)(end - p);
        if (ll == 0) return NULL;
        if (ll > n + 1 && strncasecmp(p, name, n) == 0 && p[n] == ':') {
            const char *v = p + n + 1;
            while (v < p + ll && (*v == ' ' || *v == '\t')) v++;
            size_t vl = (size_t)((p + ll) - v);
            if (vl >= out_cap) vl = out_cap - 1;
            memcpy(out, v, vl);
            out[vl] = '\0';
            return out;
        }
        if (!eol) break;
        p = eol + 2;
    }
    return NULL;
}

static void handle_request(struct client *c)
{
    char method[16];
    char path[1024];
    char *line_end;
    size_t line_len;
    char line[1200];
    size_t body_off = 0;

    line_end = memmem(c->in, c->in_len, "\r\n", 2);
    if (!line_end) {
        send_response(c, 400, "Bad Request", "application/json", "{\"error\":\"bad request\"}");
        return;
    }
    line_len = (size_t)(line_end - c->in);
    if (line_len >= sizeof(line)) line_len = sizeof(line) - 1;
    memcpy(line, c->in, line_len);
    line[line_len] = '\0';

    if (kiko_http1_parse_request_line(line, method, sizeof(method), path, sizeof(path)) != 0) {
        send_response(c, 400, "Bad Request", "application/json", "{\"error\":\"bad request\"}");
        return;
    }
    if (kiko_http1_header_end(c->in, c->in_len, &body_off) != 0) {
        send_response(c, 400, "Bad Request", "application/json", "{\"error\":\"bad request\"}");
        return;
    }

    if (strcmp(method, "GET") == 0 && strcmp(path, "/health") == 0) {
        send_response(c, 200, "OK", "application/json", "{\"ok\":true}");
        return;
    }
    if (strcmp(method, "GET") == 0 && strcmp(path, "/v1/models") == 0) {
        send_response(c, 200, "OK", "application/json",
                      "{\"object\":\"list\",\"data\":[{\"id\":\"kiko-wrt\",\"object\":\"model\"}]}");
        return;
    }
    if (strcmp(method, "POST") == 0 && strcmp(path, "/v1/chat/completions") == 0) {
        char clen[32];
        size_t content_len = 0;
        size_t have = c->in_len > body_off ? c->in_len - body_off : 0;
        const char *upstream;
        if (find_header_value(c->in, c->in_len, "Content-Length", clen, sizeof(clen))) {
            kiko_http1_parse_content_length(clen, &content_len);
        }
        if (have < content_len) {
            send_response(c, 400, "Bad Request", "application/json", "{\"error\":\"incomplete body\"}");
            return;
        }
        upstream = getenv("KIKO_UPSTREAM");
        if (upstream && upstream[0]) {
            char scheme[8], host[256], upath[1024];
            int port = 80;
            if (kiko_http1_parse_url(upstream, scheme, sizeof(scheme), host, sizeof(host), &port, upath, sizeof(upath)) == 0
                && strcmp(scheme, "http") == 0) {
                const char *body = c->in + body_off;
                char full[1200];
                int is_stream = (memmem(body, content_len, "\"stream\":true", 13) != NULL);
                if (strcmp(upath, "/") == 0) snprintf(full, sizeof(full), "%s", path);
                else snprintf(full, sizeof(full), "%s%s", upath, (strncmp(path, "/v1", 3)==0 ? path+3 : path));

                if (is_stream) {
                    struct stream_ctx ctx;
                    int st;
                    ctx.c = c; ctx.sent_headers = 0;
                    st = kiko_http_post_stream(host, port, full, "application/json", body, content_len, 30000,
                                               stream_chunk_cb, &ctx);
                    if (st < 0 && !ctx.sent_headers) {
                        send_response(c, 502, "Bad Gateway", "application/json", "{\"error\":\"upstream error\"}");
                    } else {
                        c->replied = 1;
                    }
                    return;
                } else {
                    kiko_buf rb;
                    int st;
                    kiko_buf_init(&rb, 1024 * 1024);
                    st = kiko_http_post(host, port, full, "application/json", body, content_len, &rb, 30000);
                    if (st > 0) {
                        send_response(c, st, "OK", "application/json", rb.data ? rb.data : "{}");
                    } else {
                        send_response(c, 502, "Bad Gateway", "application/json", "{\"error\":\"upstream error\"}");
                    }
                    kiko_buf_free(&rb);
                    return;
                }
            }
        }
        send_response(c, 501, "Not Implemented", "application/json",
                      "{\"error\":{\"message\":\"chat completions proxy not implemented yet\",\"type\":\"not_implemented\"}}");
        return;
    }
    send_response(c, 404, "Not Found", "application/json", "{\"error\":\"not found\"}");
}

static void client_notify_read(struct ustream *s, int bytes)
{
    struct client *c = container_of(s, struct client, sfd.stream);
    char *p;
    int n;

    (void)bytes;
    if (c->replied)
        return;
    for (;;) {
        p = ustream_get_read_buf(s, &n);
        if (!p || n <= 0)
            break;
        if (c->in_len < sizeof(c->in)) {
            size_t take = (size_t)n;
            if (take > sizeof(c->in) - c->in_len) take = sizeof(c->in) - c->in_len;
            memcpy(c->in + c->in_len, p, take);
            c->in_len += take;
        }
        ustream_consume(s, n);
        if (memmem(c->in, c->in_len, "\r\n\r\n", 4) || c->in_len == sizeof(c->in)) {
            handle_request(c);
            return;
        }
    }
}

static void accept_cb(struct uloop_fd *fd, unsigned int events)
{
    int cfd;
    struct client *c;
    (void)events;
    while (1) {
        cfd = accept(fd->fd, NULL, NULL);
        if (cfd < 0)
            return;
        fcntl(cfd, F_SETFL, fcntl(cfd, F_GETFL) | O_NONBLOCK);
        c = calloc(1, sizeof(*c));
        if (!c) { close(cfd); return; }
        c->sfd.stream.string_data = false;
        c->sfd.stream.notify_read = client_notify_read;
        c->sfd.stream.notify_state = client_notify_state;
        c->sfd.stream.notify_write = client_notify_write;
        ustream_fd_init(&c->sfd, cfd);
    }
}

int main(int argc, char **argv)
{
    const char *port = (argc > 1) ? argv[1] : "8787";
    int fd;

    uloop_init();
    fd = usock(USOCK_TCP | USOCK_SERVER | USOCK_NONBLOCK | USOCK_NUMERIC, "127.0.0.1", port);
    if (fd < 0) {
        perror("usock");
        return 1;
    }
    g_listen.fd = fd;
    g_listen.cb = accept_cb;
    uloop_fd_add(&g_listen, ULOOP_READ);
    fprintf(stderr, "kiko-wrt listening on 127.0.0.1:%s\n", port);
    uloop_run();
    uloop_done();
    close(fd);
    return 0;
}
