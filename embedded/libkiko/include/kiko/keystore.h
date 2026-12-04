/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Peter Kokosharov (see LICENSE)
 *
 * keystore.h - secret lookup (env first, then 0600 file). Stub header (L3).
 */
#ifndef KIKO_KEYSTORE_H
#define KIKO_KEYSTORE_H

/* Returns malloc'd secret string or NULL. Caller frees. */
char *kiko_keystore_get_secret(const char *name);

#endif
