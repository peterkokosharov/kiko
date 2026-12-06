#define _GNU_SOURCE
/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * Minimal test harness for libkiko.
 */

#include <stdio.h>
#include <string.h>

#include "kiko/buf.h"
#include "kiko/str.h"
#include "kiko/sse.h"
#include "kiko/tokens.h"
#include "kiko/posix.h"
#include "kiko/keystore.h"
#include "kiko/retry.h"
#include "kiko/log.h"
#include "kiko/json.h"
#include "kiko/http1.h"
#include <stdlib.h>
#include <unistd.h>
#include <sys/stat.h>
#include <fcntl.h>

static int g_fail = 0;

#define T(name) static void name(void)
#define RUN(name) do { int before = g_fail; name(); \
    printf("%s %s\n", (g_fail == before) ? "OK" : "FAIL", #name); } while(0)
#define ASSERT(x) do { if (!(x)) { \
    fprintf(stderr, "  assert failed: %s (%s:%d)\n", #x, __FILE__, __LINE__); \
    g_fail++; return; } } while(0)
#define ASSERT_EQ_INT(a,b) do { long long _a=(long long)(a), _b=(long long)(b); if (_a!=_b) { \
    fprintf(stderr, "  assert eq: %s=%lld %s=%lld (%s:%d)\n", #a,_a,#b,_b,__FILE__,__LINE__); \
    g_fail++; return; } } while(0)

T(test_buf_basic) {
    kiko_buf b;
    kiko_buf_init(&b, 16);
    ASSERT_EQ_INT(kiko_buf_append_str(&b, "hi"), 0);
    ASSERT_EQ_INT(b.len, 2);
    ASSERT(strcmp(b.data, "hi") == 0);
    ASSERT_EQ_INT(kiko_buf_append_str(&b, "!"), 0);
    ASSERT(strcmp(b.data, "hi!") == 0);
    kiko_buf_free(&b);
    ASSERT(b.data == NULL);
}

T(test_buf_cap) {
    kiko_buf b;
    kiko_buf_init(&b, 4);
    ASSERT_EQ_INT(kiko_buf_append_str(&b, "abcd"), 0);
    ASSERT_EQ_INT(kiko_buf_append_str(&b, "e"), -1); /* over cap */
    ASSERT(strcmp(b.data, "abcd") == 0); /* unchanged */
    kiko_buf_free(&b);
}

T(test_buf_reset) {
    kiko_buf b;
    kiko_buf_init(&b, 16);
    ASSERT_EQ_INT(kiko_buf_append_str(&b, "hello"), 0);
    kiko_buf_reset(&b);
    ASSERT_EQ_INT(b.len, 0);
    ASSERT_EQ_INT(kiko_buf_append_str(&b, "yo"), 0);
    ASSERT(strcmp(b.data, "yo") == 0);
    kiko_buf_free(&b);
}

T(test_str_basic) {
    kiko_str a = kiko_str_c("hello");
    kiko_str b = kiko_str_c("hello");
    kiko_str c = kiko_str_c("hell");
    ASSERT_EQ_INT(a.len, 5);
    ASSERT(kiko_str_eq(a, b));
    ASSERT(!kiko_str_eq(a, c));
    ASSERT(kiko_str_startswith(a, c));
    ASSERT(!kiko_str_startswith(c, a));
    ASSERT(kiko_str_eq_c(a, "hello"));
    ASSERT(!kiko_str_eq_c(a, "hell"));
}

T(test_buf_printf) {
    kiko_buf b;
    kiko_buf_init(&b, 32);
    ASSERT_EQ_INT(kiko_buf_printf(&b, "hi %s #%d", "kiko", 2), 0);
    ASSERT(strcmp(b.data, "hi kiko #2") == 0);
    ASSERT_EQ_INT(b.len, 10);
    kiko_buf_free(&b);
}

T(test_buf_printf_cap) {
    kiko_buf b;
    kiko_buf_init(&b, 5);
    ASSERT_EQ_INT(kiko_buf_printf(&b, "%s", "12345"), 0);
    ASSERT_EQ_INT(kiko_buf_printf(&b, "%s", "6"), -1);
    ASSERT(strcmp(b.data, "12345") == 0);
    kiko_buf_free(&b);
}

T(test_sse_encode_basic) {
    kiko_buf b;
    kiko_buf_init(&b, 256);
    ASSERT_EQ_INT(kiko_sse_encode(&b, "message", "hello", NULL), 0);
    ASSERT(strcmp(b.data, "event: message\ndata: hello\n\n") == 0);
    kiko_buf_free(&b);
}

T(test_sse_ping) {
    kiko_buf b;
    kiko_buf_init(&b, 64);
    ASSERT_EQ_INT(kiko_sse_ping(&b), 0);
    ASSERT(strcmp(b.data, ": ping\n\n") == 0);
    kiko_buf_free(&b);
}

T(test_sse_encode_multiline) {
    kiko_buf b;
    kiko_buf_init(&b, 256);
    ASSERT_EQ_INT(kiko_sse_encode(&b, NULL, "a\nb", NULL), 0);
    ASSERT(strcmp(b.data, "data: a\ndata: b\n\n") == 0);
    kiko_buf_free(&b);
}


T(test_sse_parser_basic) {
    kiko_sse_parser p;
    kiko_sse_event ev;
    int r;
    kiko_sse_parser_init(&p);
    r = kiko_sse_parser_feed(&p, "event: message", &ev);
    ASSERT_EQ_INT(r, 0);
    r = kiko_sse_parser_feed(&p, "data: hello", &ev);
    ASSERT_EQ_INT(r, 0);
    r = kiko_sse_parser_feed(&p, "", &ev);
    ASSERT_EQ_INT(r, 1);
    ASSERT(ev.event && strcmp(ev.event, "message") == 0);
    ASSERT(ev.data && strcmp(ev.data, "hello") == 0);
    kiko_sse_event_free(&ev);
    kiko_sse_parser_free(&p);
}

T(test_sse_parser_multiline_comment) {
    kiko_sse_parser p;
    kiko_sse_event ev;
    int r;
    kiko_sse_parser_init(&p);
    r = kiko_sse_parser_feed(&p, ": keepalive", &ev); ASSERT_EQ_INT(r, 0);
    r = kiko_sse_parser_feed(&p, "data: line1", &ev); ASSERT_EQ_INT(r, 0);
    r = kiko_sse_parser_feed(&p, "data: line2", &ev); ASSERT_EQ_INT(r, 0);
    r = kiko_sse_parser_feed(&p, "", &ev); ASSERT_EQ_INT(r, 1);
    ASSERT(ev.data && strcmp(ev.data, "line1\nline2") == 0);
    kiko_sse_event_free(&ev);
    kiko_sse_parser_free(&p);
}

T(test_sse_parse_next_crlf) {
    const char *s = "event: msg\r\ndata: hi\r\n\r\ndata: next\n\n";
    kiko_sse_event ev;
    size_t used = 0;
    int r = kiko_sse_parse_next(s, strlen(s), &ev, &used);
    ASSERT_EQ_INT(r, 1);
    ASSERT(ev.event && strcmp(ev.event, "msg") == 0);
    ASSERT(ev.data && strcmp(ev.data, "hi") == 0);
    kiko_sse_event_free(&ev);
    {
        kiko_sse_event ev2;
        size_t used2 = 0;
        r = kiko_sse_parse_next(s + used, strlen(s) - used, &ev2, &used2);
        ASSERT_EQ_INT(r, 1);
        ASSERT(ev2.data && strcmp(ev2.data, "next") == 0);
        kiko_sse_event_free(&ev2);
    }
}

T(test_sse_done) {
    kiko_sse_parser p; kiko_sse_event ev; int r;
    kiko_sse_parser_init(&p);
    r = kiko_sse_parser_feed(&p, "data: [DONE]", &ev); ASSERT_EQ_INT(r,0);
    r = kiko_sse_parser_feed(&p, "", &ev); ASSERT_EQ_INT(r,1);
    ASSERT_EQ_INT(kiko_sse_event_is_done(&ev), 1);
    kiko_sse_event_free(&ev);
    kiko_sse_parser_free(&p);
}




T(test_tokens_estimate) {
    ASSERT_EQ_INT(kiko_tokens_estimate_text("", 0), 0);
    ASSERT_EQ_INT(kiko_tokens_estimate_text("a", 1), 1);
    ASSERT_EQ_INT(kiko_tokens_estimate_text("abcd", 4), 1);
    ASSERT_EQ_INT(kiko_tokens_estimate_text("abcde", 5), 2);
}

T(test_posix_rss) {
    long rss = kiko_posix_rss_bytes();
    ASSERT(rss > 0);
}

T(test_posix_private_write) {
    const char *path = "/tmp/kiko_private_test";
    struct stat st;
    const char msg[] = "secret";
    ASSERT_EQ_INT(kiko_posix_write_private(path, msg, sizeof(msg)-1), 0);
    ASSERT(stat(path, &st) == 0);
    ASSERT((st.st_mode & 077) == 0);
    unlink(path);
}


T(test_keystore_env) {
    char *v;
    setenv("KIKO_TEST_SECRET", "abc123", 1);
    v = kiko_keystore_get_secret("KIKO_TEST_SECRET");
    ASSERT(v != NULL);
    ASSERT(strcmp(v, "abc123") == 0);
    free(v);
    unsetenv("KIKO_TEST_SECRET");
}

T(test_keystore_file_mode) {
    const char *path = "/tmp/kiko_test_secret";
    const char *linkp = "/tmp/kiko_test_secret_link";
    int fd = open(path, O_WRONLY|O_CREAT|O_TRUNC, 0600);
    char *v;
    ASSERT(fd >= 0);
    ASSERT(write(fd, "s3cret\n", 7) == 7);
    close(fd);
    v = kiko_keystore_get_secret_file(path);
    ASSERT(v != NULL);
    ASSERT(strcmp(v, "s3cret") == 0);
    free(v);
    chmod(path, 0644);
    v = kiko_keystore_get_secret_file(path);
    ASSERT(v == NULL);
    chmod(path, 0600);
    symlink(path, linkp);
    v = kiko_keystore_get_secret_file(linkp);
    ASSERT(v == NULL);
    unlink(linkp);
    unlink(path);
}

T(test_keystore_dir_lookup_and_set) {
    const char *dir = "/tmp/kiko_keys_test";
    const char *path = "/tmp/kiko_keys_test/MY_KEY";
    char *v;
    mkdir(dir, 0700);
    ASSERT_EQ_INT(kiko_keystore_set_secret_file(path, "topsecret"), 0);
    v = kiko_keystore_get_secret_from("MY_KEY", dir);
    ASSERT(v != NULL);
    ASSERT(strcmp(v, "topsecret") == 0);
    free(v);
    unsetenv("MY_KEY");
    setenv("MY_KEY", "envwins", 1);
    v = kiko_keystore_get_secret_from("MY_KEY", dir);
    ASSERT(v != NULL);
    ASSERT(strcmp(v, "envwins") == 0);
    free(v);
    unsetenv("MY_KEY");
    unlink(path);
    rmdir(dir);
}


T(test_retry_parse_after) {
    ASSERT(kiko_retry_parse_after_seconds("2") == 2.0);
    ASSERT(kiko_retry_parse_after_seconds(" 1.5 ") == 1.5);
    ASSERT(kiko_retry_parse_after_seconds("bad") < 0);
    ASSERT(kiko_retry_parse_after_seconds("") < 0);
}

T(test_retry_delay) {
    kiko_retry_policy p = {0};
    p.attempts = 5;
    p.base_delay_ms = 1000;
    p.max_delay_ms = 20000;
    p.budget_ms = 90000;
    p.jitter = 0;
    ASSERT_EQ_INT(kiko_retry_delay_ms(&p, 0), 1000);
    ASSERT_EQ_INT(kiko_retry_delay_ms(&p, 1), 2000);
    ASSERT_EQ_INT(kiko_retry_delay_ms(&p, 2), 4000);
    ASSERT_EQ_INT(kiko_retry_delay_ms(&p, 10), 20000);
}

T(test_retry_should_retry) {
    ASSERT_EQ_INT(kiko_retry_should_retry_status(429), 1);
    ASSERT_EQ_INT(kiko_retry_should_retry_status(503), 1);
    ASSERT_EQ_INT(kiko_retry_should_retry_status(408), 1);
    ASSERT_EQ_INT(kiko_retry_should_retry_status(400), 0);
    ASSERT_EQ_INT(kiko_retry_should_retry_status(200), 0);
    ASSERT_EQ_INT(kiko_retry_budget_exceeded(100, 90), 1);
    ASSERT_EQ_INT(kiko_retry_budget_exceeded(10, 90), 0);
}

T(test_retry_next_delay) {
    kiko_retry_policy p = {0};
    uint32_t d = 0;
    p.attempts = 3;
    p.base_delay_ms = 100;
    p.max_delay_ms = 1000;
    p.budget_ms = 5000;
    p.jitter = 0;
    ASSERT_EQ_INT(kiko_retry_next_delay_ms(&p, 0, -1, 0, &d), 1);
    ASSERT_EQ_INT((int)d, 100);
    ASSERT_EQ_INT(kiko_retry_next_delay_ms(&p, 1, 2.0, 0, &d), 1); /* retry-after wins but capped by max */
    ASSERT_EQ_INT((int)d, 1000);
    ASSERT_EQ_INT(kiko_retry_next_delay_ms(&p, 2, -1, 0, &d), 0); /* no attempts left */
    ASSERT_EQ_INT(kiko_retry_next_delay_ms(&p, 0, -1, 4990, &d), 0); /* budget */
}


T(test_log_level) {
    kiko_log_level old = kiko_log_get_level();
    kiko_log_set_level(KIKO_LOG_DEBUG);
    ASSERT_EQ_INT(kiko_log_get_level(), KIKO_LOG_DEBUG);
    kiko_log_set_level(old);
}

T(test_http1_format_response) {
    kiko_buf b;
    kiko_buf_init(&b, 256);
    ASSERT_EQ_INT(kiko_http1_format_response(&b, 200, "OK", "application/json", "{}", 2), 0);
    ASSERT(strstr(b.data, "HTTP/1.1 200 OK\r\n") != NULL);
    ASSERT(strstr(b.data, "Content-Length: 2\r\n") != NULL);
    ASSERT(strstr(b.data + b.len - 2, "{}") != NULL);
    kiko_buf_free(&b);
}

T(test_http1_header_end) {
    const char *s = "HTTP/1.1 200 OK\r\nA: b\r\n\r\nBODY";
    size_t off = 0;
    ASSERT_EQ_INT(kiko_http1_header_end(s, strlen(s), &off), 0);
    ASSERT(strcmp(s + off, "BODY") == 0);
}

T(test_http1_parse) {
    char h1[] = "Content-Type: text/event-stream\r\n";
    char h2[] = "Retry-After: 12";
    char method[16], path[64], scheme[8], host[64], urlpath[64];
    int port = 0;
    size_t cl = 0;
    ASSERT_EQ_INT(kiko_http1_parse_status_code("HTTP/1.1 200 OK"), 200);
    ASSERT_EQ_INT(kiko_http1_parse_status_code("HTTP/1.0 429 Too Many Requests"), 429);
    ASSERT_EQ_INT(kiko_http1_parse_status_code("garbage"), -1);
    ASSERT_EQ_INT(kiko_http1_header_is(h1, "content-type"), 1);
    ASSERT(strcmp(kiko_http1_header_value(h1, "Content-Type"), "text/event-stream") == 0);
    ASSERT(strcmp(kiko_http1_header_value(h2, "Retry-After"), "12") == 0);
    ASSERT_EQ_INT(kiko_http1_parse_content_length("123", &cl), 0);
    ASSERT_EQ_INT((int)cl, 123);
    ASSERT_EQ_INT(kiko_http1_parse_content_length("x", &cl), -1);
    {
        unsigned long long u = 0;
        ASSERT_EQ_INT(kiko_http1_parse_u64("42", &u), 0);
        ASSERT(u == 42ULL);
    }
    ASSERT_EQ_INT(kiko_http1_parse_request_line("POST /v1/chat/completions HTTP/1.1", method, sizeof(method), path, sizeof(path)), 0);
    ASSERT(strcmp(method, "POST") == 0);
    ASSERT(strcmp(path, "/v1/chat/completions") == 0);
    ASSERT_EQ_INT(kiko_http1_parse_url("https://api.example.com:8443/v1?x=1", scheme, sizeof(scheme), host, sizeof(host), &port, urlpath, sizeof(urlpath)), 0);
    ASSERT(strcmp(scheme, "https") == 0);
    ASSERT(strcmp(host, "api.example.com") == 0);
    ASSERT_EQ_INT(port, 8443);
    ASSERT(strcmp(urlpath, "/v1?x=1") == 0);
    ASSERT_EQ_INT(kiko_http1_parse_url("http://localhost", scheme, sizeof(scheme), host, sizeof(host), &port, urlpath, sizeof(urlpath)), 0);
    ASSERT(strcmp(scheme, "http") == 0);
    ASSERT(strcmp(host, "localhost") == 0);
    ASSERT_EQ_INT(port, 80);
    ASSERT(strcmp(urlpath, "/") == 0);
}


#ifdef KIKO_HAVE_JSONC
T(test_json_roundtrip) {
    const char *js = "{\"a\":1,\"b\":\"x\"}";
    kiko_json *v = kiko_json_loads(js, strlen(js), 1024, 16);
    kiko_buf out;
    ASSERT(v != NULL);
    kiko_buf_init(&out, 1024);
    ASSERT_EQ_INT(kiko_json_dumps(v, &out), 0);
    ASSERT(strstr(out.data, "\"a\":1") != NULL);
    ASSERT(strstr(out.data, "\"b\":\"x\"") != NULL);
    kiko_buf_free(&out);
    kiko_json_free(v);
}

T(test_json_rejects_trailing) {
    const char *js = "{\"a\":1} trailing";
    kiko_json *v = kiko_json_loads(js, strlen(js), 1024, 16);
    ASSERT(v == NULL);
}

T(test_json_getters) {
    const char *js = "{\"s\":\"hi\",\"n\":7,\"b\":true,\"o\":{\"k\":\"v\"},\"a\":[1,2]}";
    kiko_json *v = kiko_json_loads(js, strlen(js), 4096, 16);
    long long n = 0;
    int b = 0;
    kiko_json *o; kiko_json *a; kiko_json *it;
    ASSERT(v != NULL);
    ASSERT(kiko_json_get_string(v, "s") && strcmp(kiko_json_get_string(v, "s"), "hi") == 0);
    ASSERT_EQ_INT(kiko_json_get_int64(v, "n", &n), 0);
    ASSERT_EQ_INT((int)n, 7);
    ASSERT_EQ_INT(kiko_json_get_bool(v, "b", &b), 0);
    ASSERT_EQ_INT(b, 1);
    o = kiko_json_get_object(v, "o");
    ASSERT(o && kiko_json_is_object(o));
    ASSERT(strcmp(kiko_json_get_string(o, "k"), "v") == 0);
    a = kiko_json_get_array(v, "a");
    ASSERT(a && kiko_json_is_array(a));
    ASSERT_EQ_INT((int)kiko_json_array_len(a), 2);
    it = kiko_json_array_get(a, 0);
    ASSERT(it != NULL);
    kiko_json_free(it);
    kiko_json_free(a);
    kiko_json_free(o);
    kiko_json_free(v);
}

T(test_json_estimate_tokens) {
    const char *js = "{\"messages\":[{\"role\":\"user\",\"content\":\"abcd\"}]}";
    kiko_json *v = kiko_json_loads(js, strlen(js), 4096, 16);
    unsigned long long t;
    ASSERT(v != NULL);
    t = kiko_json_estimate_tokens(v);
    /* "user"(4->1) + "abcd"(4->1) = 2 */
    ASSERT(t >= 2);
    kiko_json_free(v);
}

T(test_json_openai_delta_content) {
    const char *js = "{\"choices\":[{\"delta\":{\"content\":\"Hello\"}}]}";
    kiko_json *v = kiko_json_loads(js, strlen(js), 4096, 16);
    char *s;
    ASSERT(v != NULL);
    s = kiko_json_openai_delta_content(v);
    ASSERT(s != NULL);
    ASSERT(strcmp(s, "Hello") == 0);
    free(s);
    kiko_json_free(v);
}

T(test_json_openai_message_content) {
    const char *js = "{\"choices\":[{\"message\":{\"content\":\"Hi\"}}]}";
    kiko_json *v = kiko_json_loads(js, strlen(js), 4096, 16);
    char *s;
    ASSERT(v != NULL);
    s = kiko_json_openai_message_content(v);
    ASSERT(s != NULL);
    ASSERT(strcmp(s, "Hi") == 0);
    free(s);
    kiko_json_free(v);
}
#endif









int main(void)
{
    RUN(test_buf_basic);
    RUN(test_buf_cap);
    RUN(test_buf_reset);
    RUN(test_str_basic);
    RUN(test_buf_printf);
    RUN(test_buf_printf_cap);
    RUN(test_sse_encode_basic);
    RUN(test_sse_ping);
    RUN(test_sse_encode_multiline);
    RUN(test_sse_parser_basic);
    RUN(test_sse_parser_multiline_comment);
    RUN(test_sse_parse_next_crlf);
    RUN(test_sse_done);
    RUN(test_tokens_estimate);
    RUN(test_posix_rss);
    RUN(test_posix_private_write);
    RUN(test_keystore_env);
    RUN(test_keystore_file_mode);
    RUN(test_keystore_dir_lookup_and_set);
    RUN(test_retry_parse_after);
    RUN(test_retry_delay);
    RUN(test_retry_should_retry);
    RUN(test_retry_next_delay);
    RUN(test_log_level);
    RUN(test_http1_format_response);
    RUN(test_http1_header_end);
    RUN(test_http1_parse);
#ifdef KIKO_HAVE_JSONC
    RUN(test_json_roundtrip);
    RUN(test_json_rejects_trailing);
    RUN(test_json_getters);
    RUN(test_json_estimate_tokens);
    RUN(test_json_openai_delta_content);
    RUN(test_json_openai_message_content);
#endif
    if (g_fail) {
        fprintf(stderr, "%d test(s) failed\n", g_fail);
        return 1;
    }
    printf("all ok\n");
    return 0;
}
