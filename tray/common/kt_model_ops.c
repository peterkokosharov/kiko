/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-opus-5-5
 */
#include "kt_model_ops.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "kt_json.h"

typedef struct {
    int      status;        /* HTTP status, 0 = no answer */
    kt_json *j;             /* parsed body of a 200 / 201 */
    char     code[48];
    char     msg[400];
} reply_t;

static void copy(char *dst, size_t sz, const char *src) { snprintf(dst, sz, "%s", src ? src : ""); }

/* model names and key references go into paths / queries: only [A-Za-z0-9._:/-] (no space, %, ?, # or &) */
static int path_safe(const char *s, int allow_slash)
{
    size_t i, n = s ? strlen(s) : 0;
    if (n == 0 || n > 120) return 0;
    for (i = 0; i < n; i++) {
        char ch = s[i];
        int ok = (ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') || ch == '.'
                 || ch == '_' || ch == ':' || ch == '-' || (allow_slash && ch == '/');
        if (!ok) return 0;
    }
    return 1;
}

static void error_text(const kt_mops_ctx *c, int status, const kt_json *body, reply_t *r)
{
    const kt_json *err = kt_json_get(body, "error");
    copy(r->code, sizeof r->code, kt_json_string(kt_json_get(err, "code"), ""));
    copy(r->msg, sizeof r->msg, kt_json_string(kt_json_get(err, "message"), ""));
    if (status == 401 || status == 403)
        snprintf(r->msg, sizeof r->msg, "the management API refused the token (token source: %s)",
                 c->token_source ? c->token_source : "none");
    else if (!r->msg[0] && (status == 404 || status == 405))
        snprintf(r->msg, sizeof r->msg, "this kiko does not offer it yet (HTTP %d) - please update kiko", status);
    else if (!r->msg[0])
        snprintf(r->msg, sizeof r->msg, "HTTP %d", status);
}

/* 0 = HTTP 200/201 with a JSON body in r->j (caller frees); -1 = r->msg says why */
static int call(const kt_mops_ctx *c, const char *method, const char *path, const char *body, int timeout_ms,
                reply_t *r)
{
    kt_http_resp resp;
    kt_json *j;
    int rc;
    const char *bearer = (c->token && strncmp(path, "/kiko/", 6) == 0) ? c->token : NULL;
    memset(r, 0, sizeof *r);
    memset(&resp, 0, sizeof resp);
    rc = c->http(method, c->port, path, bearer, body, timeout_ms, &resp);
    if (rc == KT_HTTP_ERR_CONNECT) {
        snprintf(r->msg, sizeof r->msg, "kiko is not running (nothing answers on 127.0.0.1:%d)", c->port);
        return -1;
    }
    if (rc != 0) {
        snprintf(r->msg, sizeof r->msg, "network error %d (no answer within %d s)", rc, timeout_ms / 1000);
        return -1;
    }
    j = kt_json_parse(resp.body, resp.body_len);
    r->status = resp.status;
    kt_http_resp_free(&resp);
    if ((r->status == 200 || r->status == 201) && j) {
        r->j = j;
        return 0;
    }
    error_text(c, r->status, j, r);
    kt_json_free(j);
    return -1;
}

/* POST .../enabled {"enabled":true}: kiko pings first.  Appends the outcome to out->message. */
static void switch_on(const kt_mops_ctx *c, const char *name, const char *verb, kt_mops_out *out)
{
    char path[192];
    reply_t r;
    snprintf(path, sizeof path, "/kiko/v1/models/%s/enabled", name);
    if (call(c, "POST", path, "{\"enabled\":true}", KT_MOPS_PING_TIMEOUT_MS, &r) == 0)
        snprintf(out->message, sizeof out->message, "%s %s and switched on (it answered the test).", name, verb);
    else if (strcmp(r.code, "ping_failed") == 0)
        snprintf(out->message, sizeof out->message, "%s %s, but it stays switched off: %s.", name, verb, r.msg);
    else
        snprintf(out->message, sizeof out->message, "%s %s, but switching it on failed: %s.", name, verb, r.msg);
    kt_json_free(r.j);
}

/* POST .../ping.  Appends the outcome to out->message. */
static void ping_after(const kt_mops_ctx *c, const char *name, const char *verb, kt_mops_out *out)
{
    char path[192];
    reply_t r;
    snprintf(path, sizeof path, "/kiko/v1/models/%s/ping", name);
    if (call(c, "POST", path, "{}", KT_MOPS_PING_TIMEOUT_MS, &r) != 0)
        snprintf(out->message, sizeof out->message, "%s %s. Ping not done: %s.", name, verb, r.msg);
    else if (kt_json_bool(kt_json_get(r.j, "ok"), 0))
        snprintf(out->message, sizeof out->message, "%s %s. Ping ok, %d ms.", name, verb,
                 (int)kt_json_number(kt_json_get(r.j, "ms"), 0.0));
    else
        snprintf(out->message, sizeof out->message, "%s %s. Ping failed: %s.", name, verb,
                 kt_json_string(kt_json_get(r.j, "error"), "no answer"));
    kt_json_free(r.j);
}

/* the create or update call; 0 = written or nothing to write (*wrote says which), -1 = refused (out says why) */
static int write_record(const kt_mops_ctx *c, const kt_model_form *now, const kt_model_form *before, int *retarget,
                        int *wrote, kt_mops_out *out)
{
    char path[192];
    char *body = before ? kt_mf_update_body(now, before, retarget) : kt_mf_create_body(now);
    reply_t r;
    int rc;
    *wrote = 0;
    if (!body) { snprintf(out->message, sizeof out->message, "Not saved: a value could not be read."); return -1; }
    if (before && strcmp(body, "{}") == 0) { free(body); return 0; }
    if (before) snprintf(path, sizeof path, "/kiko/v1/models/%s", before->orig);
    else snprintf(path, sizeof path, "/kiko/v1/models");
    rc = call(c, "POST", path, body, KT_MOPS_TIMEOUT_MS, &r);
    free(body);
    if (rc != 0) {
        copy(out->code, sizeof out->code, r.code);
        snprintf(out->message, sizeof out->message, "Not %s: %s.", before ? "saved" : "added", r.msg);
        return -1;
    }
    copy(out->name, sizeof out->name, kt_json_string(kt_json_get(r.j, "name"), now->alias));
    kt_json_free(r.j);
    *wrote = 1;
    return 0;
}

void kt_mops_save(const kt_mops_ctx *c, const kt_model_form *now, const kt_model_form *before, kt_mops_out *out)
{
    int retarget = 0, wrote = 0, enable;
    const char *verb = before ? "saved" : "added";
    memset(out, 0, sizeof *out);
    copy(out->name, sizeof out->name, now->alias);
    if (!path_safe(now->alias, 0) || (before && !path_safe(before->orig, 0))) {
        snprintf(out->message, sizeof out->message, "Not saved: the model name is not valid.");
        return;
    }
    if (write_record(c, now, before, &retarget, &wrote, out) != 0) return;
    out->ok = 1;
    out->saved = wrote;
    if (!path_safe(out->name, 0)) copy(out->name, sizeof out->name, now->alias);
    enable = now->enabled && (!before || !before->enabled || retarget);
    if (enable) switch_on(c, out->name, verb, out);
    else if (now->ping) ping_after(c, out->name, verb, out);
    else if (wrote) snprintf(out->message, sizeof out->message, "%s %s.", out->name, verb);
    else snprintf(out->message, sizeof out->message, "No changes to save.");
}

void kt_mops_delete(const kt_mops_ctx *c, const char *name, int force, kt_mops_out *out)
{
    char path[192];
    reply_t r;
    memset(out, 0, sizeof *out);
    copy(out->name, sizeof out->name, name);
    if (!path_safe(name, 0)) { snprintf(out->message, sizeof out->message, "Not deleted: the name is not valid."); return; }
    snprintf(path, sizeof path, "/kiko/v1/models/%s/delete", name);
    if (call(c, "POST", path, force ? "{\"force\":true}" : "{}", KT_MOPS_TIMEOUT_MS, &r) == 0) {
        out->ok = 1;
        snprintf(out->message, sizeof out->message, "%s deleted.", name);
    } else {
        copy(out->code, sizeof out->code, r.code);
        copy(out->message, sizeof out->message, r.msg);
    }
    kt_json_free(r.j);
}

void kt_mops_key(const kt_mops_ctx *c, const char *key_ref, kt_mops_out *out)
{
    char path[192];
    reply_t r;
    memset(out, 0, sizeof *out);
    if (!path_safe(key_ref, 1)) { snprintf(out->message, sizeof out->message, "not a key NAME"); return; }
    snprintf(path, sizeof path, "/kiko/v1/key_status?ref=%s", key_ref);
    if (call(c, "GET", path, NULL, KT_MOPS_TIMEOUT_MS, &r) == 0) {
        out->ok = 1;
        out->key_present = kt_json_bool(kt_json_get(r.j, "present"), 0);
    } else {
        copy(out->code, sizeof out->code, r.code);
        copy(out->message, sizeof out->message, r.msg);
    }
    kt_json_free(r.j);
}
