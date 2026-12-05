/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: claude-opus-5-5
 *
 * kiko_kernel.h - the C ABI of libkiko_kernel (.so on Linux/FreeBSD, .dylib on macOS). ABI version 1.
 *
 * THIS FILE IS THE CONTRACT. The Rust code (src/ffi/) implements exactly these functions, with these names,
 * types and return codes; the Python wrapper (python/kikokernel/_ffi.py) declares exactly these with ctypes.
 * Changing it needs a plan change (docs/PLAN.md section 14), never a coder decision.
 *
 * General rules (apply to every function):
 *  - Every function returns an int status (KK_OK / a positive info code / a negative KK_E* error) unless the
 *    comment says otherwise. Results come back through out-parameters.
 *  - After a negative status, kk_last_error() returns a one-line English message for the calling thread.
 *    Messages never contain header values, request bodies, URL query strings or keys.
 *  - No function lets a Rust panic cross the boundary: a panic becomes KK_EPANIC (+ last error).
 *  - Strings are kk_str: UTF-8 bytes + length, NOT NUL-terminated. {NULL, 0} is the empty string.
 *  - Input pointers are borrowed for the duration of the call only. Output kk_str pointers point into memory
 *    owned by the handle they came from and stay valid until the next call on that handle or its free.
 *  - Handles are opaque. *_free accepts NULL. Using a handle after its free is undefined (the caller's bug).
 *  - Thread safety: kk_server and kk_client may be used from many threads at once. A kk_req, kk_resp,
 *    kk_sse_parser is used by one thread at a time. A kk_ws allows one recv thread plus one send thread.
 *  - Blocking calls take timeout_ms: -1 = wait forever, 0 = do not wait, >0 = milliseconds.
 *    ctypes.CDLL releases the Python GIL during every call, so blocking here does not block Python.
 */
#ifndef KIKO_KERNEL_H
#define KIKO_KERNEL_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define KK_ABI_VERSION 1

/* ---- status codes ---------------------------------------------------------------------------------------- */
#define KK_OK          0   /* done */
#define KK_TIMEOUT     1   /* nothing arrived within timeout_ms (not an error) */
#define KK_EOF         2   /* end: stream finished, server stopped, peer closed cleanly */
#define KK_MORE        3   /* an item (event, line) was produced into the out-parameter */
#define KK_EINVAL     -1   /* bad argument (NULL handle, bad UTF-8, bad option value) */
#define KK_EIO        -2   /* local I/O error (bind, socket) */
#define KK_ECONNECT   -3   /* upstream: cannot connect (DNS, refused, proxy) */
#define KK_ETLS       -4   /* upstream: TLS handshake or certificate check failed */
#define KK_ETIMEDOUT  -5   /* upstream: timeout (connect, head or a body read) */
#define KK_ELOST      -6   /* upstream: connection lost mid-response */
#define KK_ETOOBIG    -7   /* a size limit was hit (line, body, frame, message) */
#define KK_ESMALL     -8   /* caller's buffer too small; *needed tells the size */
#define KK_ESTATE     -9   /* call not allowed in the handle's current state */
#define KK_ECLOSED   -10   /* downstream client is gone (write to a closed connection) */
#define KK_EPANIC    -99   /* internal bug: a Rust panic was caught; see kk_last_error */

/* ---- common types ---------------------------------------------------------------------------------------- */
typedef struct { const char *ptr; size_t len; } kk_str;
typedef struct { kk_str name; kk_str value; } kk_header;

typedef struct kk_server     kk_server;
typedef struct kk_req        kk_req;
typedef struct kk_client     kk_client;
typedef struct kk_resp       kk_resp;
typedef struct kk_sse_parser kk_sse_parser;
typedef struct kk_ws         kk_ws;

/* ---- S01: identity, errors, self test --------------------------------------------------------------------- */
uint32_t    kk_abi_version(void);                 /* returns KK_ABI_VERSION; no status */
const char *kk_version(void);                     /* static NUL-terminated crate version, e.g. "0.1.0" */
/* Copy the calling thread's last error message into buf (no NUL added). *needed = full length.
 * KK_OK, or KK_ESMALL when cap < needed (buf then holds the first cap bytes). Empty message = no error yet. */
int kk_last_error(char *buf, size_t cap, size_t *needed);
/* Test hook: mode 0 -> KK_OK; 1 -> KK_EINVAL with last error "selftest: invalid"; 2 -> panics inside the
 * guard, so it must return KK_EPANIC. Any other mode -> KK_EINVAL. */
int kk_selftest(int32_t mode);

/* ---- S02: events (the kernel's log), polled by one Python thread -------------------------------------------- */
#define KK_LOG_ERROR 1
#define KK_LOG_WARN  2
#define KK_LOG_INFO  3
#define KK_LOG_DEBUG 4
typedef struct {
    int32_t  level;     /* KK_LOG_* */
    uint64_t ts_ms;     /* unix time in milliseconds */
    kk_str   target;    /* module, e.g. "server", "client" */
    kk_str   msg;       /* one line; never secrets */
    uint64_t dropped;   /* events lost (queue full) since the previous kk_events_next */
} kk_event;
/* Levels above this are not queued. Default KK_LOG_INFO. KK_EINVAL outside 1..4. */
int kk_set_log_level(int32_t level);
/* Wait for the next event. KK_MORE (ev filled; its kk_str point into a thread-local buffer valid until the next
 * kk_events_next on this thread), KK_TIMEOUT. The queue holds at most 1024 events; the oldest is dropped. */
int kk_events_next(int32_t timeout_ms, kk_event *ev);

/* ---- S03-S05: HTTP/1.1 server (no TLS, no HTTP/2) --------------------------------------------------------- */
typedef struct {
    kk_str   host;              /* bind address, e.g. "127.0.0.1"; empty = "127.0.0.1" */
    uint16_t port;              /* 0 = pick a free port (see kk_server_port) */
    uint32_t max_connections;   /* 0 = 64; above it new connections get 503 and are closed */
    uint64_t max_body;          /* 0 = 32 MiB; bigger Content-Length -> 413 by the kernel */
    uint32_t max_header_bytes;  /* 0 = 64 KiB for request line + headers; above -> 431 */
    uint32_t idle_timeout_ms;   /* 0 = 300000; keep-alive connection idle longer -> closed */
    uint32_t queue_len;         /* 0 = 128; parsed requests waiting for kk_server_accept; full -> 503 */
} kk_server_opts;
typedef struct {
    uint32_t active_connections;
    uint32_t active_requests;   /* handed out by accept and not yet freed */
    uint64_t total_requests;
    uint64_t rejected;          /* 4xx/5xx answered by the kernel itself (limits, parse errors) */
} kk_server_stats;
/* Bind and start the accept thread. KK_OK, KK_EINVAL, KK_EIO (bind failed; message names host:port). */
int      kk_server_start(const kk_server_opts *opts, kk_server **out);
uint16_t kk_server_port(const kk_server *srv);    /* the bound port; 0 for NULL; no status */
/* Wait for the next parsed request. KK_OK (*out set; caller must kk_req_free it), KK_TIMEOUT,
 * KK_EOF (server stopping; no more requests). Many threads may wait here at once. */
int  kk_server_accept(kk_server *srv, int32_t timeout_ms, kk_req **out);
/* Stop: close the listener, wake every waiting accept with KK_EOF, wait up to drain_ms for active requests,
 * then close all connections. Returns KK_OK, or KK_TIMEOUT when requests were still active at the deadline. */
int  kk_server_stop(kk_server *srv, uint32_t drain_ms);
int  kk_server_stats_get(const kk_server *srv, kk_server_stats *out);
void kk_server_free(kk_server *srv);              /* stops with drain 0 if still running */

typedef struct {
    kk_str   method;            /* upper case, e.g. "POST" */
    kk_str   path;              /* percent-decoding NOT done; no query */
    kk_str   query;             /* raw text after '?', empty if none */
    kk_str   body;              /* full body (Content-Length); empty for none */
    kk_str   client_ip;
    uint16_t client_port;
    uint32_t header_count;
    uint8_t  http_minor;        /* 0 = HTTP/1.0, 1 = HTTP/1.1 */
} kk_req_info;
int kk_req_info_get(const kk_req *req, kk_req_info *out);
/* Header number index (0-based, request order; names as sent). KK_OK or KK_EINVAL (index out of range). */
int kk_req_header(const kk_req *req, uint32_t index, kk_str *name, kk_str *value);
/* Whole response with Content-Length. After it the request is answered (any further respond/stream -> KK_ESTATE).
 * The kernel adds Content-Length, Date, Connection; it refuses (KK_EINVAL) headers with CR/LF in them. */
int kk_req_respond(kk_req *req, uint16_t status, const kk_header *headers, size_t n_headers,
                   const uint8_t *body, size_t body_len);
/* Streamed response: chunked for HTTP/1.1, close-delimited for HTTP/1.0. Then write* and finally end. */
int kk_req_stream_begin(kk_req *req, uint16_t status, const kk_header *headers, size_t n_headers);
int kk_req_stream_write(kk_req *req, const uint8_t *data, size_t len);   /* KK_ECLOSED when the client left */
int kk_req_stream_ping(kk_req *req);   /* writes "event: ping\ndata: {\"type\":\"ping\"}\n\n" */
int kk_req_stream_end(kk_req *req);
/* Release the request. Not answered yet -> the kernel sends 500 {"type":"error","error":{"type":"api_error",
 * "message":"internal server error"}}. A begun stream that was not ended is cut (no final chunk). */
void kk_req_free(kk_req *req);

/* ---- S06: SSE codec -------------------------------------------------------------------------------------- */
typedef struct {
    kk_str  event;  uint8_t has_event;   /* has_event 0 = the stream gave no event name */
    kk_str  data;                        /* data lines joined with "\n" */
    kk_str  id;     uint8_t has_id;
} kk_sse_event;
/* Encode one frame exactly like kikolib.sse.encode(event, text): optional "event: <name>\n" (CR/LF in the name
 * become spaces), one "data: <line>\n" per line of data (CRLF/CR normalised to LF), then "\n".
 * event.len == 0 -> no event line. KK_OK, or KK_ESMALL with *needed. */
int kk_sse_encode(kk_str event, kk_str data, uint8_t *buf, size_t cap, size_t *needed);
int  kk_sse_parser_new(kk_sse_parser **out);
/* Feed ONE line (trailing CR/LF ignored). KK_MORE = an event was dispatched into *ev (valid until the next call
 * on this parser), KK_OK = no event yet. Same rules as kikolib.sse.Parser (WHATWG SSE). */
int  kk_sse_parser_feed(kk_sse_parser *p, kk_str line, kk_sse_event *ev);
int  kk_sse_parser_finish(kk_sse_parser *p, kk_sse_event *ev);   /* KK_MORE or KK_OK (nothing pending) */
void kk_sse_parser_free(kk_sse_parser *p);

/* ---- S07-S10: upstream HTTP client (system libcurl) --------------------------------------------------------- */
typedef struct {
    uint32_t connect_timeout_ms;   /* 0 = 10000 */
    uint32_t max_idle;             /* idle connections kept per host; 0 = 4 */
    uint32_t idle_ttl_ms;          /* 0 = 30000 */
    kk_str   user_agent;           /* empty = "kiko-kernel/<version>" */
    kk_str   ca_bundle;            /* PEM file; empty = system trust store (curl default) */
} kk_client_opts;
typedef struct {
    kk_str           method;
    kk_str           url;              /* http:// or https:// only; proxy from HTTPS_PROXY/HTTP_PROXY/NO_PROXY */
    const kk_header *headers;
    size_t           n_headers;
    const uint8_t   *body;
    size_t           body_len;
    uint32_t         timeout_ms;       /* idle timeout: fails when no byte moves for this long, no total limit; 0 = 60000 */
} kk_http_req;
typedef struct {
    uint32_t        attempts;          /* total tries incl. the first; 0 = 5 */
    uint32_t        base_delay_ms;     /* 0 = 1000 */
    uint32_t        max_delay_ms;      /* 0 = 20000 */
    uint32_t        budget_ms;         /* soft total time limit; 0 = 90000 */
    const uint16_t *retry_statuses;    /* NULL = {408,409,425,429,500,502,503,504,529} for idempotent methods.
                                        * POST/PATCH (not idempotent) retry only 429/503/529 and a connect that
                                        * failed before the first byte; 502/504 only when listed here. Never
                                        * after a timeout, a lost connection or a delivered head. */
    size_t          n_statuses;
    uint8_t         jitter;            /* 1 = full jitter uniform(0, backoff), 0 = none (tests) */
    uint32_t        ping_interval_ms;  /* 0 = 10000; waits are cut into slices of at most this */
} kk_retry;
int  kk_client_new(const kk_client_opts *opts, kk_client **out);
void kk_client_free(kk_client *c);
/* Send and wait for the response head. retry NULL = one try. ping_to non-NULL = a streaming kk_req: before each
 * wait slice the kernel calls kk_req_stream_ping on it (a gone client stops the retries -> KK_ECLOSED).
 * *attempts = tries used. KK_OK (*out set, any HTTP status), or KK_ECONNECT / KK_ETLS / KK_ETIMEDOUT / KK_ELOST
 * after the last try. Same retry semantics as kikolib.retry.send_with_retry (Retry-After seconds or HTTP date;
 * a Retry-After beyond the remaining budget returns that response at once). */
int  kk_http_send(kk_client *c, const kk_http_req *req, const kk_retry *retry, kk_req *ping_to,
                  kk_resp **out, uint32_t *attempts);
int  kk_resp_status(const kk_resp *r);            /* HTTP status (100..599), or KK_EINVAL for NULL */
uint32_t kk_resp_header_count(const kk_resp *r);  /* no status */
int  kk_resp_header(const kk_resp *r, uint32_t index, kk_str *name, kk_str *value);
/* Read raw body bytes. KK_OK (*got > 0), KK_EOF (*got == 0), KK_ETIMEDOUT, KK_ELOST.
 * buf == NULL or cap == 0 -> KK_EINVAL (*got = 0); never KK_EOF, the body is not consumed. */
int  kk_resp_read(kk_resp *r, uint8_t *buf, size_t cap, size_t *got);
/* Next body line without its CR/LF. KK_MORE, KK_EOF, KK_ETOOBIG (> 16 MiB), KK_ETIMEDOUT, KK_ELOST.
 * Do not mix kk_resp_read with line/event reads on one response. */
int  kk_resp_next_line(kk_resp *r, kk_str *line);
/* Next SSE event from the body (lines + the S06 parser). KK_MORE, KK_EOF, or the errors of next_line. */
int  kk_resp_next_event(kk_resp *r, kk_sse_event *ev);
void kk_resp_free(kk_resp *r);                     /* closes or returns the connection to the pool */

/* ---- S11: token estimate (fallback when an upstream sends no usage) --------------------------------------- */
uint64_t kk_tokens_estimate_text(kk_str text);    /* ceil(utf8 bytes / 4); 0 for empty; no status */
/* Same result as kikolib.tokens.estimate_messages(json.loads(body)). KK_OK, or KK_EINVAL (not a JSON object). */
int kk_tokens_estimate_messages(kk_str json_body, uint64_t *out);

/* ---- S12: WebSocket (RFC 6455, server side, no extensions) --------------------------------------------------- */
typedef struct {
    uint32_t max_frame;     /* 0 = 1 MiB */
    uint32_t max_message;   /* 0 = 1 MiB (after joining fragments) */
} kk_ws_opts;
#define KK_WS_TEXT   1
#define KK_WS_BINARY 2
/* Answer the upgrade (101 + Sec-WebSocket-Accept) and take over the connection. The request counts as active
 * until kk_ws_free. Origin/auth checks are the caller's job BEFORE this call. Bad upgrade headers -> the kernel
 * answers 400 (426 for a wrong version) and returns KK_EINVAL. */
int  kk_req_ws_accept(kk_req *req, const kk_ws_opts *opts, kk_ws **out);
/* Next whole message. KK_MORE (*kind = KK_WS_TEXT / KK_WS_BINARY, *msg valid until the next recv), KK_TIMEOUT,
 * KK_EOF (closed). Pings are answered inside; text that is not UTF-8 closes with 1007; too big closes with 1009. */
int  kk_ws_recv(kk_ws *ws, int32_t timeout_ms, int32_t *kind, kk_str *msg);
int  kk_ws_send(kk_ws *ws, int32_t kind, const uint8_t *data, size_t len);   /* KK_ECLOSED when gone */
int  kk_ws_close(kk_ws *ws, uint16_t code, kk_str reason);                    /* sends Close, waits <= 3 s */
void kk_ws_free(kk_ws *ws);

#ifdef __cplusplus
}
#endif
#endif /* KIKO_KERNEL_H */
