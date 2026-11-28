/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5, claude-opus-5-5
 * kt_edit.h - the shared logic of the "Edit models" panel: dirty state, role rules, the save plan and the
 * put-back after a partial failure.  No GUI, no HTTP, no threads: the presenter feeds it JSON and the
 * results of the calls, every native view only renders what the getters return.  UI thread only.
 *
 * Rules (same as the tk tray, tray/tk/edit.py):
 *   - nothing is written before a save; cancel drops every edit;
 *   - a model keeps at least one role (unticking the last one is refused with a message);
 *   - the primary role is the stored one while it stays selected, else the first remaining stored role;
 *   - roles text = selected roles, primary first, the rest in class order ("OPUS, EYES");
 *   - a part (roles / enabled) whose call failed is put back to the stored value, the others are kept;
 *   - a reload (poll, Refresh) never overwrites an unsaved edit; the part of that row the user did not touch
 *     (roles or enabled) follows the server, so a save never writes back a value another client changed.
 */
#ifndef KT_EDIT_H
#define KT_EDIT_H

#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

struct cJSON;   /* kt_json */

typedef struct kt_edit kt_edit;

kt_edit *kt_edit_new(void);
void     kt_edit_free(kt_edit *e);

/* models = the "models" array of GET /kiko/v1/models (required), classes = the "classes" array of
 * GET /kiko/v1/classes (NULL = keep the current class list).  Rows with unsaved edits keep them; all others
 * take the server's values.  0 on success; -1 on bad input or while a save runs. */
int kt_edit_load(kt_edit *e, const struct cJSON *models, const struct cJSON *classes);

/* ---- read side (what a view renders) ---- */
int         kt_edit_nmodels(const kt_edit *e);
int         kt_edit_nclasses(const kt_edit *e);
const char *kt_edit_class_name(const kt_edit *e, int c);
const char *kt_edit_model_name(const kt_edit *e, int row);
const char *kt_edit_model_status(const kt_edit *e, int row);   /* "ok", "unknown", ... */
const char *kt_edit_model_context(const kt_edit *e, int row);  /* "1M", "128k", "?" */
const char *kt_edit_model_maxout(const kt_edit *e, int row);
int         kt_edit_enabled(const kt_edit *e, int row);
int         kt_edit_has_role(const kt_edit *e, int row, int c);   /* is class c ticked in this row */
int         kt_edit_is_primary(const kt_edit *e, int row, int c);
/* "OPUS, EYES": the selected roles, primary first.  Valid until the next change of that row. */
const char *kt_edit_roles_text(const kt_edit *e, int row);
int         kt_edit_row_dirty(const kt_edit *e, int row);
int         kt_edit_dirty_count(const kt_edit *e);   /* rows with an unsaved edit */
/* The status line: "2 models changed", a refusal, a failure list, or "N unsaved changes". */
const char *kt_edit_status(const kt_edit *e);
int         kt_edit_busy(const kt_edit *e);          /* a save is running: the view disables its controls */

/* ---- edits (user actions) ---- */
void kt_edit_set_enabled(kt_edit *e, int row, int on);
/* Tick / untick class c in a row.  0 = taken; -1 = refused (the last role stays; the status line says why). */
int  kt_edit_set_role(kt_edit *e, int row, int c, int on);
void kt_edit_cancel(kt_edit *e);                      /* drop every unsaved edit */
void kt_edit_set_status(kt_edit *e, const char *text);

/* ---- save ---- */
typedef struct kt_edit_call {
    char model[96];
    int  is_roles;        /* 1 = POST .../roles, 0 = POST .../enabled */
    char path[160];
    char body[1024];      /* JSON request body */
    int  attempted;       /* set by the runner */
    int  ok;              /* set by the runner */
    char err[200];        /* set by the runner when !ok; already set by the plan = do not send (a name or body
                           * that would not fit), the runner skips it and it counts as failed */
} kt_edit_call;

/* Builds the calls a save makes (roles first, then enabled - an enable pings the model, so it goes last) and
 * marks the editor busy.  Returns malloc'd calls (free() them) and their count in *n; NULL with *n == 0 when
 * there is nothing to save (the status line says "No changes") or a save is already running. */
kt_edit_call *kt_edit_plan(kt_edit *e, int *n);
/* Applies the results: written parts become the stored state, failed parts are put back.  Clears busy and sets
 * the status line.  Returns the number of models changed. */
int kt_edit_finish(kt_edit *e, const kt_edit_call *calls, int n);

#ifdef __cplusplus
}
#endif

#endif
