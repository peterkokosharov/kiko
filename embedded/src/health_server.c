/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * Minimal uloop/ustream HTTP health server for OpenWrt (experimental skeleton).
 * Build in OpenWrt SDK (needs libubox + libustream).
 */

#include <arpa/inet.h>
#include <errno.h>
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

static struct uloop_fd g_listen;

struct client {
    struct ustream_fd sfd;
    char buf[1024];
    size_t len;
};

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

static void client_notify_read(struct ustream *s, int bytes)
{
    struct client *c = container_of(s, struct client, sfd.stream);
    char *p;
    int n;
    const char *resp =
        "HTTP/1.1 200 OK\r\n"
        "Content-Type: application/json\r\n"
        "Content-Length: 11\r\n"
        "Connection: close\r\n"
        "\r\n"
        "{\"ok\":true}";

    (void)bytes;
    for (;;) {
        p = ustream_get_read_buf(s, &n);
        if (!p || n <= 0)
            break;
        if (c->len + (size_t)n > sizeof(c->buf))
            c->len = sizeof(c->buf);
        if (c->len < sizeof(c->buf)) {
            size_t take = (size_t)n;
            if (take > sizeof(c->buf) - c->len) take = sizeof(c->buf) - c->len;
            memcpy(c->buf + c->len, p, take);
            c->len += take;
        }
        ustream_consume(s, n);
        if (memmem(c->buf, c->len, "\r\n\r\n", 4)) {
            ustream_write(s, resp, strlen(resp), false);
            ustream_write_pending(s);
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
    fprintf(stderr, "kiko-wrt health listening on 127.0.0.1:%s\n", port);
    uloop_run();
    uloop_done();
    close(fd);
    return 0;
}
