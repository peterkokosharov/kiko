/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 * kt_backend_ops.h - the calls behind the Providers screen, run on a worker thread (they block on HTTP):
 *   list:   GET  /kiko/v1/backends
 *   save:   POST /kiko/v1/backends (add, or {"from_catalogue":true}) or POST /kiko/v1/backends/{name} (only the changes)
 *   delete: POST /kiko/v1/backends/{name}/delete ({} ; 409 in_use comes back as code so the view can offer
 *           {"models":"disable"} = delete and disable its models)
 *   test:   POST /kiko/v1/backends/{name}/test (one GET <base>/models inside kiko): ok, ms, upstream model count
 *   action: POST /kiko/v1/backends/{name}/start | stop (managed backends only)
 * Every message is one plain sentence for the dialog or the status line.  No key value is ever sent or read.
 */
#ifndef KT_BACKEND_OPS_H
#define KT_BACKEND_OPS_H

#include "kt_backend_form.h"
#include "kt_model_ops.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum { KT_BR_LIST = 0, KT_BR_SAVE, KT_BR_DELETE, KT_BR_TEST, KT_BR_START, KT_BR_STOP } kt_br_kind;

typedef struct {
    int  ok;                  /* the call succeeded (test: kiko answered; see test_ok for the provider) */
    int  saved;               /* save: something was written */
    char name[48];
    char code[48];            /* error.code of a refusal ("in_use", "exists", "bad_url", ...), "" otherwise */
    char message[480];
    int  test_ok;             /* test: the provider answered */
    int  test_ms;
    int  upstream_models;     /* test: how many model ids the provider listed */
} kt_bops_out;

#define KT_BOPS_TEST_TIMEOUT_MS 30000   /* kiko waits up to 15 s for the provider */

/* The list; *out is a new list (free with kt_bk_list_free) or NULL when the call failed (o->message says why). */
void kt_bops_list(const kt_mops_ctx *c, kt_bklist **out, kt_bops_out *o);
/* before = the form as the dialog opened (NULL for a new backend). */
void kt_bops_save(const kt_mops_ctx *c, const kt_bk_form *now, const kt_bk_form *before, const kt_bklist *list,
                  kt_bops_out *o);
void kt_bops_delete(const kt_mops_ctx *c, const char *name, int disable_models, kt_bops_out *o);
void kt_bops_test(const kt_mops_ctx *c, const char *name, kt_bops_out *o);
void kt_bops_action(const kt_mops_ctx *c, const char *name, int start, kt_bops_out *o);

#ifdef __cplusplus
}
#endif

#endif
