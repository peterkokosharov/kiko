/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 * kt_backend_form.h - the "Providers" screen (kiko backends) without a GUI: the list of backends as kiko reports it
 * (GET /kiko/v1/backends), the table cells, the Add / Edit form with the same checks as kiko and as the Python tk
 * tray (tray/tk/backendsview.py), and the JSON bodies of POST /kiko/v1/backends (create, or from the catalogue) and
 * POST /kiko/v1/backends/{name} (only the changed fields).
 *
 * Key rule: the form holds only a key REFERENCE ("NVIDIA_API_KEY", "/free/NVIDIA_API_KEY", "env:CGW_TOKEN"), never a
 * key value; the list shows only "present" / "missing".  Every string is UTF-8; every function here is pure (no HTTP).
 */
#ifndef KT_BACKEND_FORM_H
#define KT_BACKEND_FORM_H

#include <stddef.h>

#include "kt_json.h"

#ifdef __cplusplus
extern "C" {
#endif

/* kiko allows a note of 500 CHARACTERS (code points); UTF-8 needs up to 4 bytes each. */
#define KT_BK_NOTE_MAX   500
#define KT_BK_NOTE_BYTES (4 * KT_BK_NOTE_MAX + 4)

/* One backend as listed.  Numbers that kiko leaves out are -1 (port, status_ms) or 0. */
typedef struct {
    char name[40];
    char kind[20];            /* provider | openai_compat | local_proxy | cli_gateway */
    char provider_type[24];
    char base_url[240];
    char profile[16];         /* "" none, else WORK | PERSONAL | FREE */
    char key_ref[112];        /* the stored reference; "" = no key */
    char launcher[16];
    char vendor[16];
    char status[16];          /* ok | down | starting | auth_failed | "" */
    char status_error[208];
    char note[KT_BK_NOTE_BYTES];
    char config_dir[260];
    int  port;
    int  status_ms;
    int  models;              /* how many models use it */
    int  managed, autostart, enabled, confidential_ok, allow_env_keys;
    int  key_present, key_legacy;
} kt_bk;

typedef struct kt_bklist kt_bklist;

/* Parses the array under "backends" (NULL or not an array = an empty list).  NULL only on out of memory. */
kt_bklist  *kt_bk_list_parse(const kt_json *backends_array);
void        kt_bk_list_free(kt_bklist *l);
int         kt_bk_list_count(const kt_bklist *l);
const kt_bk *kt_bk_list_get(const kt_bklist *l, int row);     /* NULL out of range */
int         kt_bk_list_find(const kt_bklist *l, const char *name);   /* row or -1 */
/* Case-insensitive search over name, kind, profile, base URL ("" = everything). */
int         kt_bk_matches(const kt_bk *b, const char *filter);

/* Table columns: Name | Kind | Profile | Address | Key | Status | Models.  Cells are plain UTF-8 text. */
#define KT_BK_NCOLS 7
const char *kt_bk_column_name(int col);
void        kt_bk_cell(const kt_bk *b, int col, char *buf, size_t sz);
/* "enabled, running" style one-line summary of the selected backend for the status line. */
void        kt_bk_describe(const kt_bk *b, char *buf, size_t sz);

/* String helpers (UTF-8 safe: a copy that does not fit is cut on a character boundary). */
void   kt_bk_copy(char *dst, size_t sz, const char *src);
void   kt_bk_trim_copy(char *dst, size_t sz, const char *src);
size_t kt_bk_chars(const char *s);                 /* code points, as kiko counts them */

/* The catalogue kiko can fill in (gateway/kiko_lite/backends.py CATALOGUE): names only; kiko owns the defaults. */
int         kt_bk_catalogue_count(void);
const char *kt_bk_catalogue_name(int i);

/* ---------------------------------------------------------------- the form */

typedef struct kt_bk_form {
    char orig[40];            /* name before the edit; "" = a new backend */
    char name[40];
    char kind[20];
    char provider_type[24];
    char base_url[240];
    char profile[16];
    char key[112];            /* a NAME (the profile prefix is added) or a full reference; "" = no key */
    char launcher[16];
    char port[12];            /* as typed */
    char note[KT_BK_NOTE_BYTES];
    int  confidential_ok, allow_env_keys, managed, autostart, enabled;
    int  from_catalogue;      /* Add only: take kiko's catalogue defaults for `name`; the other fields are not sent */
} kt_bk_form;

enum { KT_BK_OK = 0, KT_BK_F_NAME, KT_BK_F_KIND, KT_BK_F_PTYPE, KT_BK_F_URL, KT_BK_F_PROFILE, KT_BK_F_KEY,
       KT_BK_F_LAUNCHER, KT_BK_F_PORT, KT_BK_F_NOTE, KT_BK_F_CONF };

/* A new backend: kind openai_compat, confidential_ok and enabled ticked. */
void kt_bk_form_new(kt_bk_form *f);
/* The form of a listed backend (orig = its name). */
void kt_bk_form_from(const kt_bk *b, kt_bk_form *f);

/* The reference to send for the form's key text and profile: a typed "/p/NAME", "env:NAME", ... stays as typed; a bare
 * NAME becomes "/profile/NAME" when the profile is set.  "" when the key text is empty. */
void kt_bk_key_ref(const kt_bk_form *f, char *out, size_t sz);

/* All checks (the rules of kiko's backend table, worded as its error texts).  KT_BK_OK, or the refused field with err =
 * one plain sentence.  `list` (may be NULL) is used to refuse a name that already exists. */
int  kt_bk_validate(const kt_bk_form *f, const kt_bklist *list, char *err, size_t esz);

/* JSON bodies (malloc'd, free()).  create: {name, kind, ...} or {name, from_catalogue:true}.  update: only what
 * differs from `before` ("{}" when nothing does).  NULL on out of memory. */
char *kt_bk_create_body(const kt_bk_form *f);
char *kt_bk_update_body(const kt_bk_form *now, const kt_bk_form *before);

#ifdef __cplusplus
}
#endif

#endif
