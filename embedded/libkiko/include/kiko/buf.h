/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * buf.h - growable byte buffer with a hard cap.
 *
 * Why: C string building is error-prone (overflows, silent truncation). kiko_buf
 * owns a heap block that grows but never beyond cap. All appends fail cleanly
 * (return -1) when the cap would be exceeded; the buffer keeps its previous
 * valid content. Ownership: caller owns the struct; call kiko_buf_free() once
 * when done (safe on a zero-initialized buffer).
 */
#ifndef KIKO_BUF_H
#define KIKO_BUF_H

#include <stddef.h>

typedef struct {
    char *data;   /* NUL-terminated when len > 0 or after init; may be NULL before first append */
    size_t len;   /* bytes used, excluding NUL */
    size_t cap;   /* allocated bytes (including room for NUL) */
    size_t max;   /* hard limit on cap/len growth (bytes, excluding NUL) */
} kiko_buf;

/* Initialize an empty buffer with a hard maximum (bytes, excluding NUL).
 * max == 0 means "no appends allowed". */
void kiko_buf_init(kiko_buf *b, size_t max);

/* Append len bytes. Returns 0 on success, -1 on cap/oom (buffer unchanged on failure). */
int kiko_buf_append(kiko_buf *b, const void *data, size_t len);

/* Append a NUL-terminated C string. Returns 0 on success, -1 on cap/oom. */
int kiko_buf_append_str(kiko_buf *b, const char *s);

/* Append printf-formatted text. Returns 0 on success, -1 on cap/oom/format error.
 * On failure the buffer keeps its previous valid content. */
int kiko_buf_printf(kiko_buf *b, const char *fmt, ...);

/* Reset length to 0 (keeps allocation). */
void kiko_buf_reset(kiko_buf *b);

/* Free owned memory and zero the struct. Safe to call more than once. */
void kiko_buf_free(kiko_buf *b);

#endif
