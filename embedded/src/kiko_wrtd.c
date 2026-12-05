/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 *
 * kiko-wrt minimal HTTP server (OpenWrt uloop/ustream skeleton).
 * Routes: GET /health, GET /v1/models. Proxy routes TODO.
 */

#define _GNU_SOURCE
#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#include <libubox/uloop.h>
#include <libubox/usock.h>
#include <libubox/ustream.h>

#include "kiko/buf.h"
#include "kiko/http1.h"

struct client {
    struct ustream_fd sfd;
    char in[4096];
    size_t in_len;
    int replied;
};

static struct uloop_fd g_listen;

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

static void handle_request(struct client *c)
{
    char method[16];
    char path[1024];
    char *line_end;
    size_t line_len;
    char line[1200];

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

    if (strcmp(method, "GET") == 0 && strcmp(path, "/health") == 0) {
        send_response(c, 200, "OK", "application/json", "{\"ok\":true}");
        return;
    }
    if (strcmp(method, "GET") == 0 && strcmp(path, "/v1/models") == 0) {
        send_response(c, 200, "OK", "application/json",
                      "{\"object\":\"list\",\"data\":[{\"id\":\"kiko-wrt\",\"object\":\"model\"}]}");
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
