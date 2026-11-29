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

/* The "backends" array of GET /kiko/v1/backends (copied; NULL = none known, e.g. an older kiko).  0 on success. */
int kt_edit_set_backends(kt_edit *e, const struct cJSON *backends);
/* The raw JSON the model dialog reads (kt_model_form.h): one model object of the last load, the backends array.
 * Valid until the next kt_edit_load / kt_edit_set_backends; NULL when unknown. */
const struct cJSON *kt_edit_model_json(const kt_edit *e, int row);
const struct cJSON *kt_edit_backends_json(const kt_edit *e);

/* ---- read side (what a view renders) ---- */
int         kt_edit_nmodels(const kt_edit *e);
int         kt_edit_nclasses(const kt_edit *e);
const char *kt_edit_class_name(const kt_edit *e, int c);
const char *kt_edit_model_name(const kt_edit *e, int row);
const char *kt_edit_model_status(const kt_edit *e, int row);   /* "ok", "error", "not checked", "ping failed" */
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

/* ---- key and ping columns (GET /kiko/v1/models: key_ref, key_present, key_hint, last_ping_*) ----
 * Never a key value: key_ref is where the key lives ("keystore:NAME", "env:NAME", "dotenv:NAME" or a bare NAME),
 * key_hint is the short tail the server chooses to show. */
enum { KT_KEY_NONE = 0, KT_KEY_PRESENT = 1, KT_KEY_MISSING = 2 };
int         kt_edit_find(const kt_edit *e, const char *name);          /* row of a model, -1 when not listed */
const char *kt_edit_key_ref(const kt_edit *e, int row);                 /* "" when the model has none */
const char *kt_edit_key_text(const kt_edit *e, int row);                /* key_ref, or "no key set" */
int         kt_edit_key_state(const kt_edit *e, int row);               /* KT_KEY_* */
const char *kt_edit_key_hint(const kt_edit *e, int row);                /* "" or the server's hint */
int         kt_edit_pinging(const kt_edit *e, int row);                 /* a Ping of this row is running */
/* "Last check" cell: "pinging...", "never", "12:00" (today), "2026-11-27 12:00", with " failed" after a failed ping */
void        kt_edit_last_check(const kt_edit *e, int row, char *buf, size_t sz);
/* Why the status is what it is, for the tooltip and the line under the table:
 * "not checked yet - press Ping", "last check 12:00 failed: <error>", "last check 12:00 ok, 340 ms", "pinging..." */
void        kt_edit_status_reason(const kt_edit *e, int row, char *buf, size_t sz);
/* Marks a row as pinging (the presenter then runs the call).  0 = marked; -1 = bad row or already pinging. */
int         kt_edit_set_pinging(kt_edit *e, int row);
/* The result of POST /kiko/v1/models/{name}/ping: reply = the JSON object of an HTTP 200 ({"name","ok","ms","error",
 * "at"}), or NULL with http_status / code / message of the failure (0 / "" / text for a network problem).  Updates
 * the row's last ping at once (the next reload brings the stored values), clears pinging, sets the status line. */
void        kt_edit_ping_done(kt_edit *e, const char *name, const struct cJSON *reply, int http_status,
                              const char *code, const char *message);
/* Checks a key reference typed by the user (same rule as the server: [env:|keystore:|dotenv:]NAME, NAME =
 * [A-Za-z_][A-Za-z0-9_]{0,63}).  0 = ok and norm = the trimmed text; -1 = err says why (never repeats the text). */
int         kt_edit_check_key_ref(const char *text, char *norm, size_t nsz, char *err, size_t esz);

/* helpers, exported for the tests */
int  kt_edit_parse_iso(const char *iso, long long *epoch);   /* ISO 8601 with offset -> UTC seconds; -1 on junk */
/* "HH:MM" when iso is on the same local day as now, else "YYYY-MM-DD HH:MM"; "never" for NULL/""; "?" for junk */
void kt_edit_fmt_clock(const char *iso, long long now, char *buf, size_t sz);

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
