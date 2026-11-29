/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-opus-5-5
 * kt_model_form.h - the "Add model" / "Edit model" dialog of the Edit models window, without a GUI: the form's
 * fields, filling it from a listed model, the checks with plain messages, the JSON bodies of
 * POST /kiko/v1/models (create) and POST /kiko/v1/models/{name} (only the changed fields), and the search filter.
 *
 * Key rule: the form holds only the key NAME ("NVIDIA_API_KEY"), never a key value.  The reference sent to kiko is
 * "/<profile>/NAME" when the chosen backend has a profile (FREE, WORK, PERSONAL), else the NAME alone; an empty NAME
 * means "use the backend's own key".  Every string is UTF-8; every function is pure (no HTTP, no threads).
 */
#ifndef KT_MODEL_FORM_H
#define KT_MODEL_FORM_H

#include <stddef.h>

#include "kt_edit.h"

#ifdef __cplusplus
extern "C" {
#endif

#define KT_MF_ROLES_LEN 512

typedef struct kt_model_form {
    char orig[96];          /* the model's name before the edit; "" = a new model */
    char alias[96];         /* Name */
    char upstream[208];     /* Upstream model id */
    char backend[64];
    char profile[16];       /* the backend's profile as kiko lists it ("FREE"; "" none) */
    char key_name[72];      /* the key NAME; "" = the backend's own key */
    char context[24];       /* as typed: "", "128000", "128k", "1M" */
    char maxout[24];
    char roles[KT_MF_ROLES_LEN];   /* "OPUS,CODER": the primary first */
    int  enabled;
    int  ping;              /* ping after save */
} kt_model_form;

/* which field a check refused (the dialog puts the cursor there) */
enum { KT_MF_OK = 0, KT_MF_F_ALIAS, KT_MF_F_UPSTREAM, KT_MF_F_BACKEND, KT_MF_F_KEY, KT_MF_F_CONTEXT, KT_MF_F_MAXOUT,
       KT_MF_F_ROLES };

typedef struct {
    char name[64];
    char profile[16];       /* "" none */
    char key_name[72];      /* the NAME of the backend's own key, "" none */
    int  key_present;
} kt_mf_backend;

/* A new model: empty fields, role SONNET, Enabled and Ping after save ticked. */
void kt_mf_new(kt_model_form *f);
/* The form of a listed model (row of kt_edit).  0 = filled; -1 = no such row. */
int  kt_mf_from_edit(const kt_edit *e, int row, kt_model_form *f);
/* The backends kiko listed (kt_edit_set_backends), at most max; returns how many. */
int  kt_mf_backends(const kt_edit *e, kt_mf_backend *out, int max);

/* "", "128000", "128 000", "128k", "1M", "1.5M" -> tokens (0 = empty = not known).  0 = ok; -1 = not a number. */
int  kt_mf_parse_tokens(const char *text, long long *out);
/* A key NAME as the server takes it: letters, digits, _; not starting with a digit; at most 64.  "" is fine. */
int  kt_mf_check_key_name(const char *name, char *err, size_t esz);
/* The NAME part of a stored key reference ("/free/NAME", "env:NAME", "NAME" -> "NAME"); "" for NULL. */
const char *kt_mf_ref_name(const char *ref);
/* The reference to send for the form's key NAME and backend profile ("" when the NAME is empty). */
void kt_mf_key_ref(const kt_model_form *f, char *out, size_t sz);

/* All checks.  KT_MF_OK, or the refused field with err = one plain sentence.  e (may be NULL) is used to refuse a
 * name that another listed model already has. */
int  kt_mf_validate(const kt_model_form *f, const kt_edit *e, char *err, size_t esz);

/* Roles: is cls in the form; the primary (first) role; replace the roles by the ticked classes (primary = the old
 * primary when still ticked, else the first ticked; then the others in class order).  0 = ok; -1 = none ticked. */
int  kt_mf_has_role(const kt_model_form *f, const char *cls);
void kt_mf_primary(const kt_model_form *f, char *buf, size_t sz);
int  kt_mf_set_roles(kt_model_form *f, const char *const *classes, const unsigned char *ticks, int n);

/* JSON bodies (malloc'd, free()).  create: {alias, backend, upstream_model, roles, key_ref?, context_window?,
 * max_output?}.  update: only what differs from before ("{}" when nothing does); *retarget = the backend or the
 * upstream id changed (kiko then disables the model).  NULL when out of memory or a number does not parse. */
char *kt_mf_create_body(const kt_model_form *f);
char *kt_mf_update_body(const kt_model_form *now, const kt_model_form *before, int *retarget);

/* Search box: 1 when filter ("" = all) occurs, case-insensitive, in the name, upstream id, backend or roles. */
int  kt_mf_matches(const kt_model_form *f, const char *filter);

#ifdef __cplusplus
}
#endif

#endif
