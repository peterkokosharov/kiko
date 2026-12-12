/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 * kt_backend_body.c - the JSON bodies of the Providers screen (create, from catalogue, update = changed fields only).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "kt_backend_form.h"
#include "kt_util.h"

#define copy kt_bk_copy
#define trim_copy kt_bk_trim_copy

/* ---------------------------------------------------------------- bodies */

static char *print_free(kt_json *obj)
{
    char *s = obj ? cJSON_PrintUnformatted(obj) : NULL;
    char *out = s ? kt_strdup(s) : NULL;
    if (s) cJSON_free(s);
    cJSON_Delete(obj);
    return out;
}

/* text field: absent when equal to before; null when cleared; the text otherwise. */
static void put_text(kt_json *o, const char *key, const char *now, const char *before, int create)
{
    char a[KT_BK_NOTE_BYTES], b[KT_BK_NOTE_BYTES];
    trim_copy(a, sizeof a, now);
    trim_copy(b, sizeof b, before);
    if (create) { if (a[0]) cJSON_AddStringToObject(o, key, a); return; }
    if (strcmp(a, b) == 0) return;
    if (a[0]) cJSON_AddStringToObject(o, key, a);
    else cJSON_AddNullToObject(o, key);
}

static void put_port(kt_json *o, const char *now, const char *before, int create)
{
    char a[12], b[12];
    trim_copy(a, sizeof a, now);
    trim_copy(b, sizeof b, before);
    if (create && !a[0]) return;
    if (!create && strcmp(a, b) == 0) return;
    if (a[0]) cJSON_AddNumberToObject(o, "port", (double)atoi(a));
    else cJSON_AddNullToObject(o, "port");
}

static void put_flag(kt_json *o, const char *key, int now, const int *before)
{
    if (before && (now != 0) == (*before != 0)) return;
    cJSON_AddBoolToObject(o, key, now != 0);
}

static char *body(const kt_bk_form *now, const kt_bk_form *before)
{
    kt_json *o = cJSON_CreateObject();
    int create = before == NULL;
    char kref[112], bref[112];
    if (!o) return NULL;
    if (create) {
        cJSON_AddStringToObject(o, "name", now->name);
        if (now->from_catalogue) {
            cJSON_AddTrueToObject(o, "from_catalogue");
            return print_free(o);
        }
    }
    if (create || strcmp(now->kind, before->kind) != 0) cJSON_AddStringToObject(o, "kind", now->kind);
    put_text(o, "provider_type", now->provider_type, before ? before->provider_type : "", create);
    put_text(o, "base_url", now->base_url, before ? before->base_url : "", create);
    kt_bk_key_ref(now, kref, sizeof kref);
    if (before) kt_bk_key_ref(before, bref, sizeof bref); else bref[0] = '\0';
    put_text(o, "key_ref", kref, bref, create);
    put_text(o, "profile", now->profile, before ? before->profile : "", create);
    put_text(o, "launcher", now->launcher, before ? before->launcher : "", create);
    put_port(o, now->port, before ? before->port : "", create);
    put_text(o, "note", now->note, before ? before->note : "", create);
    put_flag(o, "confidential_ok", now->confidential_ok, before ? &before->confidential_ok : NULL);
    put_flag(o, "allow_env_keys", now->allow_env_keys, before ? &before->allow_env_keys : NULL);
    put_flag(o, "managed", now->managed, before ? &before->managed : NULL);
    put_flag(o, "autostart", now->autostart, before ? &before->autostart : NULL);
    put_flag(o, "enabled", now->enabled, before ? &before->enabled : NULL);
    return print_free(o);
}

char *kt_bk_create_body(const kt_bk_form *f) { return body(f, NULL); }
char *kt_bk_update_body(const kt_bk_form *now, const kt_bk_form *before) { return body(now, before); }
