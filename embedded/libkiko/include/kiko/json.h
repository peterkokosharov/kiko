/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * json.h - small JSON helpers over json-c (parse with limits, typed getters, dump).
 */
#ifndef KIKO_JSON_H
#define KIKO_JSON_H

#include <stddef.h>
#include "kiko/buf.h"

/* Opaque parsed JSON value wrapper (wraps json-c object). */
typedef struct kiko_json kiko_json;

/* Parse JSON text with size/depth caps. Returns NULL on error. */
kiko_json *kiko_json_loads(const char *text, size_t len, size_t max_bytes, int max_depth);

/* Serialize to compact JSON into out. Returns 0 on success, -1 on error. */
int kiko_json_dumps(const kiko_json *v, kiko_buf *out);

/* Object helpers. Return NULL/0 on missing or type mismatch. */
const char *kiko_json_get_string(const kiko_json *obj, const char *key);
int kiko_json_get_int64(const kiko_json *obj, const char *key, long long *out);
int kiko_json_get_bool(const kiko_json *obj, const char *key, int *out);
kiko_json *kiko_json_get_object(const kiko_json *obj, const char *key);
kiko_json *kiko_json_get_array(const kiko_json *obj, const char *key);
size_t kiko_json_array_len(const kiko_json *arr);
kiko_json *kiko_json_array_get(const kiko_json *arr, size_t idx);
int kiko_json_is_object(const kiko_json *v);
int kiko_json_is_array(const kiko_json *v);

/* Rough token estimate by walking strings in JSON and summing bytes/4. */
unsigned long long kiko_json_estimate_tokens(const kiko_json *v);

/* Return copied string for OpenAI delta content (choices[0].delta.content), or NULL.
 * Caller frees returned string. */
char *kiko_json_openai_delta_content(const kiko_json *root);

/* Return copied string for OpenAI message content (choices[0].message.content), or NULL.
 * Caller frees returned string. */
char *kiko_json_openai_message_content(const kiko_json *root);

void kiko_json_free(kiko_json *v);

#endif
