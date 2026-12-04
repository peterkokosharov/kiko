/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 *
 * json.c - small JSON helpers over json-c.
 */

#include "kiko/json.h"

#include <stdlib.h>
#include <string.h>

#include <json-c/json.h>

struct kiko_json {
    struct json_object *obj;
};

kiko_json *kiko_json_loads(const char *text, size_t len, size_t max_bytes, int max_depth)
{
    struct json_tokener *tok;
    struct json_object *obj;
    kiko_json *v;
    enum json_tokener_error err;

    if (!text) return NULL;
    if (max_bytes > 0 && len > max_bytes) return NULL;
    if (max_depth <= 0) max_depth = 32;

    tok = json_tokener_new_ex(max_depth);
    if (!tok) return NULL;
    obj = json_tokener_parse_ex(tok, text, (int)len);
    err = json_tokener_get_error(tok);
    if (err != json_tokener_success || !obj) {
        if (obj) json_object_put(obj);
        json_tokener_free(tok);
        return NULL;
    }
    /* ensure no trailing garbage */
    if ((size_t)tok->char_offset != len) {
        json_object_put(obj);
        json_tokener_free(tok);
        return NULL;
    }
    json_tokener_free(tok);

    v = (kiko_json *)malloc(sizeof(*v));
    if (!v) { json_object_put(obj); return NULL; }
    v->obj = obj;
    return v;
}

int kiko_json_dumps(const kiko_json *v, kiko_buf *out)
{
    const char *s;
    if (!v || !v->obj || !out) return -1;
    s = json_object_to_json_string_ext(v->obj, JSON_C_TO_STRING_PLAIN);
    if (!s) return -1;
    return kiko_buf_append_str(out, s);
}

void kiko_json_free(kiko_json *v)
{
    if (!v) return;
    if (v->obj) json_object_put(v->obj);
    free(v);
}
