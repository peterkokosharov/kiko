/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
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

static kiko_json *wrap(struct json_object *obj)
{
    kiko_json *v;
    if (!obj) return NULL;
    v = (kiko_json *)malloc(sizeof(*v));
    if (!v) return NULL;
    v->obj = json_object_get(obj);
    return v;
}

static struct json_object *field(const kiko_json *obj, const char *key)
{
    struct json_object *val = NULL;
    if (!obj || !obj->obj || !key) return NULL;
    if (!json_object_is_type(obj->obj, json_type_object)) return NULL;
    if (!json_object_object_get_ex(obj->obj, key, &val)) return NULL;
    return val;
}

const char *kiko_json_get_string(const kiko_json *obj, const char *key)
{
    struct json_object *v = field(obj, key);
    if (!v || !json_object_is_type(v, json_type_string)) return NULL;
    return json_object_get_string(v);
}

int kiko_json_get_int64(const kiko_json *obj, const char *key, long long *out)
{
    struct json_object *v = field(obj, key);
    if (!v || !json_object_is_type(v, json_type_int) || !out) return -1;
    *out = (long long)json_object_get_int64(v);
    return 0;
}

int kiko_json_get_bool(const kiko_json *obj, const char *key, int *out)
{
    struct json_object *v = field(obj, key);
    if (!v || !json_object_is_type(v, json_type_boolean) || !out) return -1;
    *out = json_object_get_boolean(v) ? 1 : 0;
    return 0;
}

kiko_json *kiko_json_get_object(const kiko_json *obj, const char *key)
{
    struct json_object *v = field(obj, key);
    if (!v || !json_object_is_type(v, json_type_object)) return NULL;
    return wrap(v);
}

kiko_json *kiko_json_get_array(const kiko_json *obj, const char *key)
{
    struct json_object *v = field(obj, key);
    if (!v || !json_object_is_type(v, json_type_array)) return NULL;
    return wrap(v);
}

size_t kiko_json_array_len(const kiko_json *arr)
{
    if (!arr || !arr->obj || !json_object_is_type(arr->obj, json_type_array)) return 0;
    return (size_t)json_object_array_length(arr->obj);
}

kiko_json *kiko_json_array_get(const kiko_json *arr, size_t idx)
{
    struct json_object *v;
    if (!arr || !arr->obj || !json_object_is_type(arr->obj, json_type_array)) return NULL;
    v = json_object_array_get_idx(arr->obj, (size_t)idx);
    if (!v) return NULL;
    return wrap(v);
}

int kiko_json_is_object(const kiko_json *v)
{
    return (v && v->obj && json_object_is_type(v->obj, json_type_object)) ? 1 : 0;
}

int kiko_json_is_array(const kiko_json *v)
{
    return (v && v->obj && json_object_is_type(v->obj, json_type_array)) ? 1 : 0;
}

static unsigned long long est_str(const char *s)
{
    size_t n = s ? strlen(s) : 0;
    if (n == 0) return 0;
    return (unsigned long long)((n + 3) / 4);
}

static unsigned long long est_obj(struct json_object *obj)
{
    unsigned long long total = 0;
    enum json_type t;
    if (!obj) return 0;
    t = json_object_get_type(obj);
    switch (t) {
    case json_type_string:
        total += est_str(json_object_get_string(obj));
        break;
    case json_type_object: {
        json_object_object_foreach(obj, key, val) {
            (void)key;
            total += est_obj(val);
        }
        break;
    }
    case json_type_array: {
        size_t i, n = (size_t)json_object_array_length(obj);
        for (i = 0; i < n; i++) total += est_obj(json_object_array_get_idx(obj, i));
        break;
    }
    default:
        break;
    }
    return total;
}

unsigned long long kiko_json_estimate_tokens(const kiko_json *v)
{
    if (!v || !v->obj) return 0;
    return est_obj(v->obj);
}

char *kiko_json_openai_delta_content(const kiko_json *root)
{
    struct json_object *choices, *c0, *delta, *content;
    const char *s;
    size_t n;
    char *out;
    if (!root || !root->obj || !json_object_is_type(root->obj, json_type_object)) return NULL;
    if (!json_object_object_get_ex(root->obj, "choices", &choices)) return NULL;
    if (!json_object_is_type(choices, json_type_array) || json_object_array_length(choices) < 1) return NULL;
    c0 = json_object_array_get_idx(choices, 0);
    if (!c0 || !json_object_object_get_ex(c0, "delta", &delta)) return NULL;
    if (!json_object_object_get_ex(delta, "content", &content)) return NULL;
    if (!json_object_is_type(content, json_type_string)) return NULL;
    s = json_object_get_string(content);
    if (!s) return NULL;
    n = strlen(s);
    out = (char *)malloc(n + 1);
    if (!out) return NULL;
    memcpy(out, s, n + 1);
    return out;
}

char *kiko_json_openai_message_content(const kiko_json *root)
{
    struct json_object *choices, *c0, *msg, *content;
    const char *s;
    size_t n;
    char *out;
    if (!root || !root->obj || !json_object_is_type(root->obj, json_type_object)) return NULL;
    if (!json_object_object_get_ex(root->obj, "choices", &choices)) return NULL;
    if (!json_object_is_type(choices, json_type_array) || json_object_array_length(choices) < 1) return NULL;
    c0 = json_object_array_get_idx(choices, 0);
    if (!c0 || !json_object_object_get_ex(c0, "message", &msg)) return NULL;
    if (!json_object_object_get_ex(msg, "content", &content)) return NULL;
    if (!json_object_is_type(content, json_type_string)) return NULL;
    s = json_object_get_string(content);
    if (!s) return NULL;
    n = strlen(s);
    out = (char *)malloc(n + 1);
    if (!out) return NULL;
    memcpy(out, s, n + 1);
    return out;
}
