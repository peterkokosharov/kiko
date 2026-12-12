/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: unknown (before 2026-11-24), claude-sonnet-5-5, claude-opus-5-5
 * kt_view.h - the GUI-neutral contract between the common core and a per-OS GUI layer.
 *
 * A GUI layer (native/win32, native/gtk, later TQt in C++) fills in a kt_view (struct of function
 * pointers) and receives a kt_events (the presenter's callbacks) through bind().
 *
 * THREADING RULE: every kt_view function and every kt_events callback runs on the UI thread, except
 * post_to_ui and quit, which may be called from ANY thread.  Blocking work (HTTP, process control)
 * runs on the presenter's worker threads; results come back through post_to_ui.
 *
 * OWNERSHIP: pointers handed to a kt_view function (menu items, dialog, strings) are valid only for
 * the duration of the call.  The view copies what it keeps.  All strings are UTF-8.
 */
#ifndef KT_VIEW_H
#define KT_VIEW_H

#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    KT_STATE_STARTING = 0,   /* blue   */
    KT_STATE_OK,             /* green  */
    KT_STATE_DEGRADED,       /* orange: answers, but /health is not ok */
    KT_STATE_DOWN            /* red    */
} kt_state;

typedef struct {
    const char *id;       /* what on_menu_item receives; NULL/"" for separators and the status line */
    const char *label;    /* UTF-8 */
    int         enabled;
    int         separator;
} kt_menu_item;

/* ---- dialog model ---- */

typedef struct {
    char *id;
    char *label;
} kt_button;

/* Layout, top to bottom: summary label; body = table (columns + rows) when ncols > 0, otherwise a
 * read-only multi-line text; footer label; button row (buttons + a Close button the view adds).
 * "kind" is unique: showing a kind that is already open updates and re-focuses it. */
typedef struct kt_dialog {
    char       *kind;
    char       *title;
    char       *summary;
    char       *text;
    char       *footer;
    int         ncols;
    char      **columns;
    int         nrows;
    char      **cells;      /* nrows * ncols, row-major */
    int         nbuttons;
    kt_button  *buttons;
    int         rowcap;
    int         btncap;
} kt_dialog;

kt_dialog *kt_dialog_new(const char *kind, const char *title);   /* strings are copied */
void       kt_dialog_free(kt_dialog *d);
void       kt_dialog_set_summary(kt_dialog *d, const char *s);
void       kt_dialog_set_text(kt_dialog *d, const char *s);
void       kt_dialog_set_footer(kt_dialog *d, const char *s);
/* Columns must be added before any row. */
int        kt_dialog_add_column(kt_dialog *d, const char *name);
/* cells: exactly ncols strings (missing ones may be NULL). */
int        kt_dialog_add_row(kt_dialog *d, const char *const *cells);
int        kt_dialog_add_button(kt_dialog *d, const char *id, const char *label);

/* ---- events: view -> presenter ---- */

struct kt_edit;   /* kt_edit.h: the state of the "Edit models" panel */
struct kt_model_form;   /* kt_model_form.h: the fields of the Add / Edit model dialog */

/* ---- model dialog results (optional; see kt_view.model_done) ---- */
typedef enum { KT_MR_SAVE = 0, KT_MR_DELETE, KT_MR_KEY } kt_mr_kind;

typedef struct {               /* presenter -> view; valid only during the call */
    kt_mr_kind  kind;
    int         ok;            /* SAVE: written (enable / ping may still have failed: see message); DELETE: deleted */
    const char *name;          /* the model (SAVE: its new name) */
    const char *code;          /* a refusal's error code ("last_of_role", "exists", ...), "" otherwise */
    const char *message;       /* one plain sentence */
    const char *key_ref;       /* KEY: the reference that was checked */
    int         key_present;   /* KEY */
} kt_model_result;

/* ---- Providers screen (optional; see kt_view.show_providers) ---- */
struct kt_bklist;        /* kt_backend_form.h: the backends as kiko lists them */
struct kt_bk_form;       /* kt_backend_form.h: the fields of the Add / Edit provider dialog */
typedef enum { KT_PR_LIST = 0, KT_PR_SAVE, KT_PR_DELETE, KT_PR_TEST, KT_PR_START, KT_PR_STOP } kt_prov_kind;

typedef struct {               /* presenter -> view; valid only during the call */
    kt_prov_kind kind;
    int          ok;           /* the call succeeded (TEST: kiko answered, see test_ok); SAVE with no change is ok too */
    const char  *name;
    const char  *code;         /* a refusal's error code ("in_use", "exists", "bad_url", "invalid", ...), "" otherwise */
    const char  *message;      /* one plain sentence */
    int          test_ok;      /* TEST: the provider answered */
    int          test_ms;
    int          upstream_models;
} kt_prov_result;

/* ---- Export / Import window (optional; texts and rules in kt_exchange.h) ---- */
typedef enum { KT_EX_EXPORT = 0, KT_EX_PREVIEW, KT_EX_APPLY, KT_EX_DOCTOR } kt_ex_action;

typedef struct {               /* view -> presenter; data is copied before the call returns */
    kt_ex_action action;
    const char  *fmt;          /* "xml", "yaml", "litellm" (ignored by DOCTOR) */
    const char  *data;         /* PREVIEW / APPLY: the file's bytes (text, no NUL) */
    size_t       len;
    int          retarget;     /* allow_retarget=1 */
    int          prune;        /* prune=1: delete models that are not in the file */
} kt_exchange_req;

typedef struct {               /* presenter -> view; valid only during the call */
    kt_ex_action action;
    int          ok;
    const char  *message;      /* one line for the message bar */
    const char  *text;         /* PREVIEW / APPLY / DOCTOR: the report as lines ("" otherwise) */
    const char  *data;         /* EXPORT: the file content (the view writes it where the user chose) */
    size_t       len;
    int          can_apply;    /* PREVIEW: Apply may be offered */
} kt_exchange_result;

typedef struct kt_events {
    void *ctx;
    void (*on_menu_item)(void *ctx, const char *item_id);
    void (*on_default_action)(void *ctx);                                  /* tray icon double-click */
    void (*on_dialog_button)(void *ctx, const char *kind, const char *button_id);
    void (*on_dialog_closed)(void *ctx, const char *kind);
    /* "Edit models" panel (only when the view has show_models_edit).  row = model row, cls = class index as
     * in kt_edit_class_name().  After each event the presenter calls show_models_edit again, so the view
     * re-reads the state (a refused untick puts the check box back that way). */
    void (*on_edit_enabled)(void *ctx, int row, int on);
    void (*on_edit_role)(void *ctx, int row, int cls, int on);
    void (*on_edit_save)(void *ctx);       /* "Save changes" */
    void (*on_edit_cancel)(void *ctx);     /* "Cancel": drop every unsaved edit, the window stays */
    void (*on_edit_closed)(void *ctx);     /* the window is gone (close box, Esc): edits are dropped */
    /* Ping one row (row >= 0) or every row that is not pinging yet (row = -1): POST /kiko/v1/models/{name}/ping on a
     * worker; the row shows "pinging..." until the answer, then Last check / the status reason follow it. */
    void (*on_edit_ping)(void *ctx, int row);
    /* Set the key reference of a row (POST /kiko/v1/models/{name}/key_ref): "keystore:NAME", "env:NAME", ... */
    void (*on_edit_key_ref)(void *ctx, int row, const char *key_ref);
    void (*on_exchange)(void *ctx, const kt_exchange_req *req);   /* Export / Import window */
    /* Model dialog (only when the view has model_done).  Save: before = the form as the dialog opened, NULL for a new
     * model; the presenter checks it again, writes it, switches it on / pings it and answers with model_done(SAVE).
     * Delete: force = 0 first; a 409 last_of_role comes back as model_done(DELETE, code "last_of_role") so the view can
     * ask once more and send force = 1.  Key check: is a key stored under key_ref (model_done(KEY)).  Data is copied
     * before the call returns. */
    void (*on_model_save)(void *ctx, const struct kt_model_form *now, const struct kt_model_form *before);
    void (*on_model_delete)(void *ctx, const char *name, int force);
    void (*on_model_key_check)(void *ctx, const char *key_ref);
    /* Providers screen (only when the view has show_providers and providers_done).  Every call is answered with
     * providers_done and then show_providers (the reloaded list).  Save: before = the form as the dialog opened, NULL for
     * a new provider.  Delete: disable_models = 0 first; a 409 code "in_use" comes back so the view can ask once more
     * and send disable_models = 1.  Data is copied before the call returns. */
    void (*on_prov_refresh)(void *ctx);
    void (*on_prov_save)(void *ctx, const struct kt_bk_form *now, const struct kt_bk_form *before);
    void (*on_prov_delete)(void *ctx, const char *name, int disable_models);
    void (*on_prov_test)(void *ctx, const char *name);
    void (*on_prov_action)(void *ctx, const char *name, int start);    /* managed backends: Start (1) / Stop (0) */
    void (*on_prov_closed)(void *ctx);                                 /* the window is gone */
} kt_events;

/* ---- the view: presenter -> GUI layer ---- */

typedef void (*kt_ui_fn)(void *arg);

typedef struct kt_view {
    void       *ctx;
    const char *key_store_label;   /* label of the Keys dialog wallet button; NULL = no button */

    void (*bind)(void *ctx, const kt_events *events);
    int  (*claim_single_instance)(void *ctx);                 /* 0 = another tray already runs */
    void (*set_state)(void *ctx, kt_state state, const char *tooltip);
    void (*set_menu)(void *ctx, const kt_menu_item *items, int n);
    void (*show_dialog)(void *ctx, const kt_dialog *dialog);  /* create, or update + focus */
    void (*notify)(void *ctx, const char *text);              /* balloon / desktop notification */
    void (*open_key_store)(void *ctx);                        /* Credential Manager / seahorse */
    void (*post_to_ui)(void *ctx, kt_ui_fn fn, void *arg);    /* ANY thread; fn runs on the UI thread */
    void (*run)(void *ctx);                                   /* event loop; returns after quit() */
    void (*quit)(void *ctx);                                  /* ANY thread; makes run() return */
    /* OPTIONAL (NULL = the Models menu item shows the read-only table).  Create the "Edit models" window, or
     * re-sync it (focus = 1: bring it to the front, as a menu click does; 0: a refresh after an edit, a poll or a save
     * must never steal the focus): per model row an Enabled check box, the Roles as plain text (focus, then a
     * second click / Enter opens a list of ALL classes, each with a check box; Enter / click outside commits, Esc
     * drops), the Key reference with its present / missing state, Status (+ kt_edit_status_reason), Last check and
     * a Ping action; a status line (kt_edit_status), and the buttons Save changes / Cancel (disabled while
     * kt_edit_busy) and Ping all.  The kt_edit is valid only during the call. */
    void (*show_models_edit)(void *ctx, const struct kt_edit *edit, int focus);
    /* OPTIONAL (NULL = no "Export / Import..." menu item).  Create or raise the Export / Import window. */
    void (*show_exchange)(void *ctx);
    /* OPTIONAL (required with show_exchange): the result of an on_exchange request. */
    void (*exchange_done)(void *ctx, const kt_exchange_result *result);
    /* OPTIONAL (NULL = the Edit models window offers no Add / Edit / Delete): the answer to on_model_save,
     * on_model_delete or on_model_key_check.  After a SAVE or DELETE the presenter also reloads the table. */
    void (*model_done)(void *ctx, const kt_model_result *result);
    /* OPTIONAL (NULL = no "Providers..." menu item; required together with providers_done): create or re-sync the
     * Providers window with the list of backends and one status line (focus = 1: bring it to the front, as a menu click
     * does; 0: a refresh must never steal the focus).  The list is valid only during the call. */
    void (*show_providers)(void *ctx, const struct kt_bklist *list, const char *status, int focus);
    void (*providers_done)(void *ctx, const kt_prov_result *result);
} kt_view;

#ifdef __cplusplus
}
#endif

#endif
