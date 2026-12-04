/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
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

void kiko_json_free(kiko_json *v);

#endif
