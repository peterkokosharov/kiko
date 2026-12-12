/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 */
#include "kt_backend_ops.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void copy(char *dst, size_t sz, const char *src) { snprintf(dst, sz, "%s", src ? src : ""); }

static int name_safe(const char *s)
{
    size_t i, n = s ? strlen(s) : 0;
    if (n == 0 || n > 32) return 0;
    for (i = 0; i < n; i++)
        if (!((s[i] >= 'a' && s[i] <= 'z') || (s[i] >= '0' && s[i] <= '9') || s[i] == '-')) return 0;
    return 1;
}

static void refused(const kt_mops_reply *r, kt_bops_out *o, const char *prefix)
{
    copy(o->code, sizeof o->code, r->code);
    if (strcmp(r->code, "in_use") == 0)
        snprintf(o->message, sizeof o->message, "%s%s", prefix, r->msg[0] ? r->msg : "models still use this backend");
    else if (strcmp(r->code, "backend_running") == 0)
        snprintf(o->message, sizeof o->message, "%sStop the backend first (Stop), then delete it.", prefix);
    else
        snprintf(o->message, sizeof o->message, "%s%s", prefix, r->msg);
}

void kt_bops_list(const kt_mops_ctx *c, kt_bklist **out, kt_bops_out *o)
{
    kt_mops_reply r;
    memset(o, 0, sizeof *o);
    *out = NULL;
    if (kt_mops_call(c, "GET", "/kiko/v1/backends", NULL, KT_MOPS_TIMEOUT_MS, &r) != 0) {
        copy(o->code, sizeof o->code, r.code);
        snprintf(o->message, sizeof o->message, "Providers not loaded: %s", r.msg);
        return;
    }
    *out = kt_bk_list_parse(kt_json_get(r.j, "backends"));
    kt_json_free(r.j);
    if (!*out) { snprintf(o->message, sizeof o->message, "Providers not loaded: out of memory"); return; }
    o->ok = 1;
    snprintf(o->message, sizeof o->message, "%d provider%s.", kt_bk_list_count(*out), kt_bk_list_count(*out) == 1 ? "" : "s");
}

void kt_bops_save(const kt_mops_ctx *c, const kt_bk_form *now, const kt_bk_form *before, const kt_bklist *list,
                  kt_bops_out *o)
{
    char err[300], path[96], *body;
    kt_mops_reply r;
    const char *verb = before ? "saved" : "added";
    memset(o, 0, sizeof *o);
    copy(o->name, sizeof o->name, now->name);
    if (kt_bk_validate(now, before ? NULL : list, err, sizeof err) != KT_BK_OK) {
        snprintf(o->message, sizeof o->message, "Not %s: %s", verb, err);
        copy(o->code, sizeof o->code, "invalid");
        return;
    }
    if (before && !name_safe(before->orig)) {
        snprintf(o->message, sizeof o->message, "Not saved: the backend name is not valid.");
        return;
    }
    body = before ? kt_bk_update_body(now, before) : kt_bk_create_body(now);
    if (!body) { snprintf(o->message, sizeof o->message, "Not %s: a value could not be read.", verb); return; }
    if (before && strcmp(body, "{}") == 0) {
        free(body);
        o->ok = 1;
        snprintf(o->message, sizeof o->message, "No changes to save.");
        return;
    }
    if (before) snprintf(path, sizeof path, "/kiko/v1/backends/%s", before->orig);
    else snprintf(path, sizeof path, "/kiko/v1/backends");
    if (kt_mops_call(c, "POST", path, body, KT_MOPS_TIMEOUT_MS, &r) != 0) {
        free(body);
        refused(&r, o, before ? "Not saved: " : "Not added: ");
        return;
    }
    free(body);
    kt_json_free(r.j);
    o->ok = 1;
    o->saved = 1;
    snprintf(o->message, sizeof o->message, "%s %s.", o->name, verb);
}

void kt_bops_delete(const kt_mops_ctx *c, const char *name, int disable_models, kt_bops_out *o)
{
    char path[96];
    kt_mops_reply r;
    memset(o, 0, sizeof *o);
    copy(o->name, sizeof o->name, name);
    if (!name_safe(name)) { snprintf(o->message, sizeof o->message, "Not deleted: the name is not valid."); return; }
    snprintf(path, sizeof path, "/kiko/v1/backends/%s/delete", name);
    if (kt_mops_call(c, "POST", path, disable_models ? "{\"models\":\"disable\"}" : "{}", KT_MOPS_TIMEOUT_MS, &r) != 0) {
        refused(&r, o, "");
        return;
    }
    kt_json_free(r.j);
    o->ok = 1;
    snprintf(o->message, sizeof o->message, disable_models ? "%s deleted; its models are disabled." : "%s deleted.", name);
}

void kt_bops_test(const kt_mops_ctx *c, const char *name, kt_bops_out *o)
{
    char path[96];
    kt_mops_reply r;
    const kt_json *up;
    memset(o, 0, sizeof *o);
    copy(o->name, sizeof o->name, name);
    if (!name_safe(name)) { snprintf(o->message, sizeof o->message, "Not tested: the name is not valid."); return; }
    snprintf(path, sizeof path, "/kiko/v1/backends/%s/test", name);
    if (kt_mops_call(c, "POST", path, "{}", KT_BOPS_TEST_TIMEOUT_MS, &r) != 0) {
        refused(&r, o, "Test not done: ");
        return;
    }
    o->ok = 1;
    o->test_ok = kt_json_bool(kt_json_get(r.j, "ok"), 0);
    o->test_ms = (int)kt_json_number(kt_json_get(r.j, "ms"), 0.0);
    up = kt_json_get(r.j, "upstream_models");
    o->upstream_models = (int)kt_json_count(up);
    if (o->test_ok)
        snprintf(o->message, sizeof o->message, "%s: ok, %d ms, %d model%s listed by the provider.", name, o->test_ms,
                 o->upstream_models, o->upstream_models == 1 ? "" : "s");
    else
        snprintf(o->message, sizeof o->message, "%s: failed (%s): %s", name, kt_json_string(kt_json_get(r.j, "status"), "down"),
                 kt_json_string(kt_json_get(r.j, "error"), "no answer"));
    kt_json_free(r.j);
}

void kt_bops_action(const kt_mops_ctx *c, const char *name, int start, kt_bops_out *o)
{
    char path[96];
    kt_mops_reply r;
    memset(o, 0, sizeof *o);
    copy(o->name, sizeof o->name, name);
    if (!name_safe(name)) { snprintf(o->message, sizeof o->message, "The name is not valid."); return; }
    snprintf(path, sizeof path, "/kiko/v1/backends/%s/%s", name, start ? "start" : "stop");
    if (kt_mops_call(c, "POST", path, "{}", KT_MOPS_TIMEOUT_MS * 2, &r) != 0) {
        if (strcmp(r.code, "not_managed") == 0)
            snprintf(o->message, sizeof o->message, "%s is not managed by kiko: it has no Start / Stop.", name);
        else
            snprintf(o->message, sizeof o->message, "%s not %s: %s", name, start ? "started" : "stopped", r.msg);
        copy(o->code, sizeof o->code, r.code);
        return;
    }
    o->ok = 1;
    if (start) snprintf(o->message, sizeof o->message, "%s started (process %d).", name,
                        (int)kt_json_number(kt_json_get(r.j, "pid"), 0.0));
    else snprintf(o->message, sizeof o->message, "%s stopped.", name);
    kt_json_free(r.j);
}
