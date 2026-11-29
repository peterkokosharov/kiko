/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-opus-5-5
 * kt_model_ops.h - the calls behind the model dialog, run on a worker thread (they block on HTTP):
 *   save:   POST /kiko/v1/models (add) or POST /kiko/v1/models/{name} (edit, only the changed fields), then
 *           POST .../enabled {"enabled":true} when the model should be on (kiko pings it first and leaves it off
 *           when it does not answer), else POST .../ping when "Ping after save" is ticked;
 *   delete: POST /kiko/v1/models/{name}/delete ({} or {"force":true}); 409 last_of_role comes back as code;
 *   key:    GET /kiko/v1/key_status?ref=... (present or not; never a value).
 * Every message is one plain sentence for the dialog or the status line.  No key value is ever sent or read.
 */
#ifndef KT_MODEL_OPS_H
#define KT_MODEL_OPS_H

#include <stddef.h>

#include "kt_http.h"
#include "kt_model_form.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    kt_http_fn  http;           /* never NULL */
    int         port;
    const char *token;          /* management token (NULL = none); only sent to /kiko/ paths */
    const char *token_source;   /* for "the management API refused the token (token source: ...)" */
} kt_mops_ctx;

typedef struct {
    int  ok;                    /* save: the record was written (enable / ping may still have failed: see message) */
    int  saved;                 /* save: something was written (a create or an update) */
    char name[96];              /* the model's (new) name */
    char code[48];              /* error.code of a refusal ("last_of_role", "exists", ...), "" otherwise */
    char message[480];
    int  key_present;           /* key */
} kt_mops_out;

#define KT_MOPS_TIMEOUT_MS      15000
#define KT_MOPS_PING_TIMEOUT_MS 60000   /* the server waits up to 40 s for a ping */

/* before = the form as the dialog opened (NULL for a new model). */
void kt_mops_save(const kt_mops_ctx *c, const kt_model_form *now, const kt_model_form *before, kt_mops_out *out);
void kt_mops_delete(const kt_mops_ctx *c, const char *name, int force, kt_mops_out *out);
void kt_mops_key(const kt_mops_ctx *c, const char *key_ref, kt_mops_out *out);

#ifdef __cplusplus
}
#endif

#endif
