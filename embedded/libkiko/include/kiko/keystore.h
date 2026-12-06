/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 * AI models: unknown (OpenCode Agent), claude-sonnet-5-5
 *
 * keystore.h - secret lookup (env first, then 0600 file). Stub header (L3).
 */
#ifndef KIKO_KEYSTORE_H
#define KIKO_KEYSTORE_H

/* Returns malloc'd secret string or NULL. Caller frees.
 * Lookup order: environment variable `name`, else NULL.
 * (File-based lookup is provided by kiko_keystore_get_secret_file.) */
char *kiko_keystore_get_secret(const char *name);

/* Read secret from a regular file (mode 0600, not symlink). Returns malloc'd string or NULL. */
char *kiko_keystore_get_secret_file(const char *path);

/* Lookup secret: env var `name` first, then file <dir>/<name> (0600). Returns malloc'd string or NULL. */
char *kiko_keystore_get_secret_from(const char *name, const char *dir);

/* Write secret to path with mode 0600 (overwrites). Returns 0 on success, -1 on error. */
int kiko_keystore_set_secret_file(const char *path, const char *value);

#endif
