/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: unknown (before 2026-11-24), claude-sonnet-5-5, claude-opus-5-5
 */
#include "kt_presenter.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "kt_backend_ops.h"
#include "kt_edit.h"
#include "kt_exchange.h"
#include "kt_json.h"
#include "kt_mask.h"
#include "kt_model_form.h"
#include "kt_model_ops.h"
#include "kt_thread.h"
#include "kt_util.h"

#define KT_HTTP_TIMEOUT_MS 3000
#define KT_ENABLE_TIMEOUT_MS 60000   /* enabling a model pings it first: the server waits up to 40 s */
#define KT_PING_TIMEOUT_MS 60000     /* POST .../ping: the server waits up to 40 s */
#define KT_KEYREF_TIMEOUT_MS 15000
#define KT_EXPORT_TIMEOUT_MS 30000
#define KT_IMPORT_TIMEOUT_MS 60000
#define KT_DOCTOR_TIMEOUT_MS 15000

struct kt_presenter {
    kt_view    view;
    kt_host    host;
    kt_events  events;

    int        port;
    char      *token;
    char      *token_source;
    char      *command_text;
    char      *version;
    int        poll_interval_ms;
    int        start_grace_ms;
    kt_http_fn http;

    kt_worker *worker;
    kt_worker *ping_worker;   /* pings run here, one after the other, so loads and saves never wait for them */
    kt_thread  poll_th;
    int        poll_started;
    kt_mutex   mu;          /* guards stop and starting_until */
    kt_cond    poll_wake;
    int        stop;
    uint64_t   starting_until;   /* kt_now_ms deadline; 0 = none */
    int        edit_polling;     /* the Edit models window is open: polls refresh it (guarded by mu) */
    unsigned   edit_gen;         /* bumped when a save starts and ends: older loads are stale (guarded by mu) */

    /* UI-thread-only state */
    kt_state   state;
    int        have_state;
    int        busy;
    char       tooltip[160];
    kt_edit   *edit;        /* the Edit models state; created on first use */
    int        edit_open;   /* the Edit models window is (being) shown */
    int        model_busy;  /* a model dialog save / delete runs */
    kt_bklist *bk;          /* the Providers list as last loaded (NULL = none yet) */
    char       bk_status[480];
    int        prov_busy;   /* a Providers call runs */
    int        prov_open;   /* the Providers window is (being) shown */
};

/* ---------------------------------------------------------------- small helpers */

static void post(kt_presenter *p, kt_ui_fn fn, void *arg) { p->view.post_to_ui(p->view.ctx, fn, arg); }

static void set_starting_until(kt_presenter *p, uint64_t t)
{
    kt_mutex_lock(&p->mu);
    p->starting_until = t;
    kt_mutex_unlock(&p->mu);
}

static const char *state_word(kt_state s)
{
    switch (s) {
    case KT_STATE_OK:       return "running";
    case KT_STATE_DEGRADED: return "degraded";
    case KT_STATE_DOWN:     return "not running";
    default:                return "starting";
    }
}

/* ---------------------------------------------------------------- UI thread: menu and state */

static void rebuild_menu(kt_presenter *p)
{
    kt_menu_item m[24];
    char status[64];
    int n = 0;
    int down = p->state == KT_STATE_DOWN;
    int idle = !p->busy;

    snprintf(status, sizeof status, "kiko: %s", state_word(p->state));
#define ITEM(i, l, e) do { m[n].id = (i); m[n].label = (l); m[n].enabled = (e); m[n].separator = 0; n++; } while (0)
#define SEP() do { m[n].id = ""; m[n].label = ""; m[n].enabled = 0; m[n].separator = 1; n++; } while (0)
    ITEM("", status, 0);
    SEP();
    ITEM(KT_ID_START, "Start kiko", idle && down);
    ITEM(KT_ID_STOP, "Stop kiko", idle && !down);
    ITEM(KT_ID_RESTART, "Restart kiko", idle);
    SEP();
    ITEM(KT_ID_STATUS, "Status", 1);
    ITEM(KT_ID_LOGS, "Logs", 1);
    ITEM(KT_ID_MODELS, "Models", 1);
    if (p->view.show_providers && p->view.providers_done) ITEM(KT_ID_PROVIDERS, "Providers...", 1);
    if (p->view.show_exchange && p->view.exchange_done) ITEM(KT_ID_EXCHANGE, "Export / Import...", 1);
    ITEM(KT_ID_CLASSES, "Model classes", 1);
    ITEM(KT_ID_KEYS, "Keys", 1);
    ITEM(KT_ID_COSTS, "Costs", 1);
    ITEM(KT_ID_SETTINGS, "Settings", 1);
    ITEM(KT_ID_ABOUT, "About", 1);
    SEP();
    ITEM(KT_ID_QUIT, "Quit", 1);
#undef ITEM
#undef SEP
    p->view.set_menu(p->view.ctx, m, n);
}

typedef struct { kt_presenter *p; kt_state s; char text[160]; } ui_state;

static void ui_apply_state(void *arg)
{
    ui_state *u = (ui_state *)arg;
    kt_presenter *p = u->p;
    kt_state prev = p->state;
    int had = p->have_state;

    p->state = u->s;
    p->have_state = 1;
    if (!had || u->s != prev || strcmp(p->tooltip, u->text) != 0) {
        snprintf(p->tooltip, sizeof p->tooltip, "%s", u->text);
        p->view.set_state(p->view.ctx, u->s, p->tooltip);
    }
    if (!had || u->s != prev) rebuild_menu(p);
    if (had && (prev == KT_STATE_OK || prev == KT_STATE_DEGRADED) && u->s == KT_STATE_DOWN && !p->busy)
        p->view.notify(p->view.ctx, "kiko stopped responding");
    free(u);
}

typedef struct { kt_presenter *p; char text[256]; } ui_text;

static void ui_notify(void *arg)
{
    ui_text *u = (ui_text *)arg;
    u->p->view.notify(u->p->view.ctx, u->text);
    free(u);
}

static void post_notify(kt_presenter *p, const char *text)
{
    ui_text *u = (ui_text *)calloc(1, sizeof *u);
    if (!u) return;
    u->p = p;
    snprintf(u->text, sizeof u->text, "%s", text);
    post(p, ui_notify, u);
}

/* ---------------------------------------------------------------- worker: polling */

static int http_call_t(kt_presenter *p, const char *method, const char *path, const char *body,
                       kt_http_resp *r, int timeout_ms)
{
    /* The token goes only to the management API, never to /health. */
    const char *bearer = (p->token && strncmp(path, "/kiko/", 6) == 0) ? p->token : NULL;
    return p->http(method, p->port, path, bearer, body, timeout_ms, r);
}

static int http_call(kt_presenter *p, const char *method, const char *path, const char *body,
                     kt_http_resp *r)
{
    return http_call_t(p, method, path, body, r, KT_HTTP_TIMEOUT_MS);
}

static void edit_poll_refresh(kt_presenter *p);   /* poll thread: refresh the open Edit models window */

static void poll_and_post(kt_presenter *p)
{
    kt_http_resp r;
    ui_state *u = (ui_state *)calloc(1, sizeof *u);
    int rc;
    if (!u) return;
    u->p = p;
    memset(&r, 0, sizeof r);
    rc = http_call(p, "GET", "/health", NULL, &r);
    if (rc != 0) {
        uint64_t until;
        kt_mutex_lock(&p->mu);
        until = p->starting_until;
        kt_mutex_unlock(&p->mu);
        if (until != 0 && kt_now_ms() < until) {
            u->s = KT_STATE_STARTING;
            snprintf(u->text, sizeof u->text, "KIKO: starting...");
        } else {
            u->s = KT_STATE_DOWN;
            snprintf(u->text, sizeof u->text, "KIKO: not running (port %d)", p->port);
        }
    } else {
        kt_json *j = kt_json_parse(r.body, r.body_len);
        const char *st = kt_json_string(kt_json_get(j, "status"), "");
        if (r.status == 200 && (strcmp(st, "ok") == 0 || strcmp(st, "healthy") == 0)) {
            u->s = KT_STATE_OK;
            snprintf(u->text, sizeof u->text, "KIKO: running (port %d)", p->port);
            set_starting_until(p, 0);
        } else {
            u->s = KT_STATE_DEGRADED;
            snprintf(u->text, sizeof u->text, "KIKO: degraded (HTTP %d)", r.status);
        }
        kt_json_free(j);
    }
    kt_http_resp_free(&r);
    post(p, ui_apply_state, u);
    if (rc == 0) edit_poll_refresh(p);
}

static void poll_job(void *arg) { poll_and_post((kt_presenter *)arg); }

void kt_presenter_poll_now(kt_presenter *p) { kt_worker_submit(p->worker, poll_job, NULL, p); }

static void poll_thread_main(void *arg)
{
    kt_presenter *p = (kt_presenter *)arg;
    kt_mutex_lock(&p->mu);
    while (!p->stop) {
        kt_mutex_unlock(&p->mu);
        poll_and_post(p);
        kt_mutex_lock(&p->mu);
        if (p->stop) break;
        kt_cond_wait_ms(&p->poll_wake, &p->mu, (unsigned)p->poll_interval_ms);
    }
    kt_mutex_unlock(&p->mu);
}

/* ---------------------------------------------------------------- actions: start/stop/restart */

typedef struct { kt_presenter *p; kt_action a; } action_job;
typedef struct { kt_presenter *p; int ok; char msg[256]; } ui_done;

static void ui_action_done(void *arg)
{
    ui_done *u = (ui_done *)arg;
    kt_presenter *p = u->p;
    p->busy = 0;
    p->view.notify(p->view.ctx, u->msg);
    rebuild_menu(p);
    kt_presenter_poll_now(p);
    free(u);
}

static void action_run(void *arg)
{
    action_job *j = (action_job *)arg;
    kt_presenter *p = j->p;
    ui_done *u = (ui_done *)calloc(1, sizeof *u);
    if (u) {
        u->p = p;
        if (!p->host.service) {
            snprintf(u->msg, sizeof u->msg, "Service control is not available on this platform");
        } else {
            u->ok = p->host.service(p->host.ctx, j->a, u->msg, sizeof u->msg) == 0;
        }
        if (u->msg[0] == '\0') snprintf(u->msg, sizeof u->msg, u->ok ? "Done" : "The action failed");
        if (u->ok && j->a != KT_ACT_STOP)
            set_starting_until(p, kt_now_ms() + (uint64_t)p->start_grace_ms);
        else
            set_starting_until(p, 0);
        post(p, ui_action_done, u);
    }
    free(j);
}

static void action_drop(void *arg) { free(arg); }

static void start_action(kt_presenter *p, kt_action a)
{
    action_job *j;
    if (p->busy) return;
    j = (action_job *)calloc(1, sizeof *j);
    if (!j) return;
    j->p = p;
    j->a = a;
    p->busy = 1;
    if (a != KT_ACT_STOP) {
        set_starting_until(p, kt_now_ms() + (uint64_t)p->start_grace_ms);
        p->state = KT_STATE_STARTING;
        snprintf(p->tooltip, sizeof p->tooltip, "KIKO: starting...");
        p->view.set_state(p->view.ctx, p->state, p->tooltip);
    }
    rebuild_menu(p);
    if (kt_worker_submit(p->worker, action_run, action_drop, j) != 0) {
        free(j);
        p->busy = 0;
        rebuild_menu(p);
    }
}

/* ---------------------------------------------------------------- worker: management API */

typedef enum { API_OK, API_DOWN, API_UNAVAILABLE, API_UNAUTH, API_ERROR } api_rc;

/* GET path; on API_OK *out is the parsed JSON root (caller frees).  err gets a short reason. */
static api_rc api_call_t(kt_presenter *p, const char *method, const char *path, const char *body,
                         kt_json **out, char *err, size_t errsz, int timeout_ms)
{
    kt_http_resp r;
    kt_json *j;
    int rc;

    *out = NULL;
    err[0] = '\0';
    memset(&r, 0, sizeof r);
    rc = http_call_t(p, method, path, body, &r, timeout_ms);
    if (rc == KT_HTTP_ERR_CONNECT) return API_DOWN;
    if (rc != 0) {
        snprintf(err, errsz, "network error %d", rc);
        return API_ERROR;
    }
    j = kt_json_parse(r.body, r.body_len);
    if (r.status == 200 && j) {
        kt_http_resp_free(&r);
        *out = j;
        return API_OK;
    }
    snprintf(err, errsz, "%s",
             kt_json_string(kt_json_get(kt_json_get(j, "error"), "message"), ""));
    kt_json_free(j);
    rc = r.status;
    kt_http_resp_free(&r);
    if (rc == 404 || rc == 405) return API_UNAVAILABLE;
    if (rc == 401 || rc == 403) return API_UNAUTH;
    if (err[0] == '\0') snprintf(err, errsz, "HTTP %d", rc);
    return API_ERROR;
}

static api_rc api_call(kt_presenter *p, const char *method, const char *path, const char *body,
                       kt_json **out, char *err, size_t errsz)
{
    return api_call_t(p, method, path, body, out, err, errsz, KT_HTTP_TIMEOUT_MS);
}

static void problem_text(kt_presenter *p, api_rc rc, const char *err, kt_sb *sb)
{
    switch (rc) {
    case API_DOWN:
        kt_sb_printf(sb, "kiko is not running (nothing answers on 127.0.0.1:%d).", p->port);
        break;
    case API_UNAVAILABLE:
        kt_sb_append(sb, "Management API not available: this kiko version has no /kiko/v1 endpoints yet.");
        break;
    case API_UNAUTH:
        kt_sb_printf(sb, "The management API refused the token (token source: %s).", p->token_source);
        break;
    default:
        kt_sb_printf(sb, "Management API error: %s", err[0] ? err : "unknown");
        break;
    }
}

/* ---------------------------------------------------------------- worker: dialog builders */

static kt_dialog *new_dialog(const char *kind, const char *title)
{
    kt_dialog *d = kt_dialog_new(kind, title);
    if (d) kt_dialog_add_button(d, "refresh", "Refresh");
    return d;
}

static kt_dialog *problem_dialog(kt_presenter *p, const char *kind, const char *title, api_rc rc,
                                 const char *err)
{
    kt_sb sb;
    char *s;
    kt_dialog *d = new_dialog(kind, title);
    if (!d) return NULL;
    kt_sb_init(&sb);
    problem_text(p, rc, err, &sb);
    s = kt_sb_take(&sb);
    kt_dialog_set_summary(d, s);
    free(s);
    return d;
}

static kt_dialog *build_table(kt_presenter *p, const char *kind, const char *title, const char *path,
                              const char *array_key, const char *const *cols, const char *const *fields,
                              int ncols, unsigned token_cols)
{
    kt_json *j;
    char err[160];
    api_rc rc = api_call(p, "GET", path, NULL, &j, err, sizeof err);
    kt_dialog *d;
    const kt_json *arr;
    size_t i;
    int c;
    char summary[64];

    if (rc != API_OK) return problem_dialog(p, kind, title, rc, err);
    d = new_dialog(kind, title);
    if (!d) { kt_json_free(j); return NULL; }
    for (c = 0; c < ncols; c++) kt_dialog_add_column(d, cols[c]);
    arr = kt_json_get(j, array_key);
    for (i = 0; i < kt_json_count(arr); i++) {
        const kt_json *it = kt_json_at(arr, i);
        const char *cells[6] = {0};
        char flag[6][32];
        for (c = 0; c < ncols && c < 6; c++) {
            const kt_json *f = kt_json_get(it, fields[c]);
            if (token_cols & (1u << c)) {   /* token counts: 1M / 128k / "?" when null or missing */
                kt_fmt_tokens(kt_json_is_number(f), kt_json_number(f, 0.0), flag[c], sizeof flag[c]);
                cells[c] = flag[c];
            } else if (kt_json_is_bool(f)) {
                snprintf(flag[c], sizeof flag[c], "%s", kt_json_bool(f, 0) ? "yes" : "no");
                cells[c] = flag[c];
            } else if (kt_json_is_number(f)) {
                snprintf(flag[c], sizeof flag[c], "%.0f", kt_json_number(f, 0.0));
                cells[c] = flag[c];
            } else {
                cells[c] = kt_json_string(f, "");
            }
        }
        kt_dialog_add_row(d, cells);
    }
    snprintf(summary, sizeof summary, "%d entries", d->nrows);
    kt_dialog_set_summary(d, summary);
    kt_json_free(j);
    return d;
}

static kt_dialog *build_models(kt_presenter *p)
{
    static const char *const cols[] = { "Name", "Roles", "Enabled", "Status", "Context", "Max out" };
    static const char *const fields[] = { "name", "roles_text", "enabled", "status", "context_window", "max_output" };
    return build_table(p, "models", "kiko - Models", "/kiko/v1/models", "models", cols, fields, 6, 0x30u);
}

static kt_dialog *build_classes(kt_presenter *p)
{
    static const char *const cols[] = { "Class", "Keyword", "Role" };
    static const char *const fields[] = { "name", "keyword", "role" };
    kt_dialog *d = build_table(p, "classes", "kiko - Model classes", "/kiko/v1/classes", "classes",
                               cols, fields, 3, 0u);
    if (d && d->ncols > 0)
        kt_dialog_set_footer(d, "Read-only here. A class is changed with POST /kiko/v1/models/{name}/class.");
    return d;
}

static kt_dialog *build_keys(kt_presenter *p)
{
    kt_json *j;
    char err[160];
    api_rc rc = api_call(p, "GET", "/kiko/v1/keys", NULL, &j, err, sizeof err);
    kt_dialog *d;
    const kt_json *arr;
    size_t i;

    if (rc != API_OK) {
        d = problem_dialog(p, "keys", "kiko - Keys", rc, err);
    } else {
        d = new_dialog("keys", "kiko - Keys");
        if (!d) { kt_json_free(j); return NULL; }
        kt_dialog_add_column(d, "Key");
        kt_dialog_add_column(d, "Status");
        arr = kt_json_get(j, "keys");
        /* Only the NAME and the present flag are read.  No other field is ever looked at. */
        for (i = 0; i < kt_json_count(arr); i++) {
            const kt_json *it = kt_json_at(arr, i);
            char label[96];
            const char *cells[2];
            kt_mask_key_label(label, sizeof label, kt_json_string(kt_json_get(it, "name"), ""));
            cells[0] = label;
            cells[1] = kt_mask_status_word(kt_json_bool(kt_json_get(it, "present"), 0));
            kt_dialog_add_row(d, cells);
        }
        kt_dialog_set_summary(d, "Key values are never fetched or shown; only whether each key exists.");
        kt_json_free(j);
    }
    if (d && p->view.key_store_label) kt_dialog_add_button(d, "open_keystore", p->view.key_store_label);
    return d;
}

static kt_dialog *build_costs(kt_presenter *p)
{
    kt_json *j;
    char err[160], summary[200];
    api_rc rc = api_call(p, "GET", "/kiko/v1/costs?days=30", NULL, &j, err, sizeof err);
    kt_dialog *d;
    const kt_json *arr, *cap;
    size_t i;

    if (rc != API_OK) return problem_dialog(p, "costs", "kiko - Costs", rc, err);
    d = new_dialog("costs", "kiko - Costs");
    if (!d) { kt_json_free(j); return NULL; }
    kt_dialog_add_column(d, "Model");
    kt_dialog_add_column(d, "USD");
    kt_dialog_add_column(d, "Tokens in");
    kt_dialog_add_column(d, "Tokens out");
    arr = kt_json_get(j, "per_model");
    for (i = 0; i < kt_json_count(arr); i++) {
        const kt_json *it = kt_json_at(arr, i);
        char usd[32], tin[32], tout[32];
        const char *cells[4];
        snprintf(usd, sizeof usd, "%.4f", kt_json_number(kt_json_get(it, "usd"), 0.0));
        snprintf(tin, sizeof tin, "%.0f", kt_json_number(kt_json_get(it, "tokens_in"), 0.0));
        snprintf(tout, sizeof tout, "%.0f", kt_json_number(kt_json_get(it, "tokens_out"), 0.0));
        cells[0] = kt_json_string(kt_json_get(it, "model"), "?");
        cells[1] = usd;
        cells[2] = tin;
        cells[3] = tout;
        kt_dialog_add_row(d, cells);
    }
    cap = kt_json_get(j, "cap_usd");
    if (kt_json_is_number(cap))
        snprintf(err, sizeof err, ", monthly cap $%.2f", kt_json_number(cap, 0.0));
    else
        snprintf(err, sizeof err, ", no cap set");
    snprintf(summary, sizeof summary, "Today $%.4f; last %.0f days $%.4f%s",
             kt_json_number(kt_json_get(j, "today_usd"), 0.0), kt_json_number(kt_json_get(j, "days"), 30.0),
             kt_json_number(kt_json_get(j, "period_usd"), 0.0), err);
    kt_dialog_set_summary(d, summary);
    kt_json_free(j);
    return d;
}

static kt_dialog *build_logs(kt_presenter *p)
{
    kt_json *j;
    char err[160];
    api_rc rc = api_call(p, "GET", "/kiko/v1/logs?lines=200", NULL, &j, err, sizeof err);
    kt_dialog *d;
    const kt_json *arr;
    char *text;
    char **clean;
    size_t i, n;

    if (rc != API_OK) return problem_dialog(p, "logs", "kiko - Logs", rc, err);
    d = new_dialog("logs", "kiko - Logs");
    if (!d) { kt_json_free(j); return NULL; }
    arr = kt_json_get(j, "lines");
    n = kt_json_count(arr);
    clean = (char **)calloc(n ? n : 1, sizeof *clean);
    for (i = 0; clean && i < n; i++) {
        /* The server redacts; redact again here as a last line of defence. */
        clean[i] = kt_mask_redact(kt_json_string(kt_json_at(arr, i), ""));
    }
    /* Newest entry first (the server sends oldest-first); every view shows the text from the top. */
    text = clean ? kt_log_newest_first((const char *const *)clean, n) : NULL;
    for (i = 0; clean && i < n; i++) free(clean[i]);
    free(clean);
    kt_dialog_set_text(d, text ? text : "");
    free(text);
    kt_dialog_set_summary(d, "Last 200 log lines, newest first (secrets redacted).");
    kt_json_free(j);
    return d;
}

static kt_dialog *build_status(kt_presenter *p)
{
    kt_http_resp r;
    kt_json *j = NULL, *st = NULL;
    char err[160];
    kt_sb sb;
    char *text;
    kt_dialog *d = new_dialog("status", "kiko - Status");
    int rc;
    api_rc arc;

    if (!d) return NULL;
    kt_sb_init(&sb);
    memset(&r, 0, sizeof r);
    rc = http_call(p, "GET", "/health", NULL, &r);
    kt_sb_printf(&sb, "Address: http://127.0.0.1:%d\n", p->port);
    if (rc != 0) {
        kt_sb_append(&sb, "Health: no answer (kiko is not running)\n");
    } else {
        j = kt_json_parse(r.body, r.body_len);
        kt_sb_printf(&sb, "Health: HTTP %d, status \"%s\"\n", r.status,
                     kt_json_string(kt_json_get(j, "status"), "?"));
    }
    kt_json_free(j);
    kt_http_resp_free(&r);
    if (rc == 0) {
        arc = api_call(p, "GET", "/kiko/v1/status", NULL, &st, err, sizeof err);
        if (arc == API_OK) {
            double up = kt_json_number(kt_json_get(st, "uptime_s"), -1.0);
            kt_sb_printf(&sb, "Version: %s\n", kt_json_string(kt_json_get(st, "version"), "?"));
            if (up >= 0.0)
                kt_sb_printf(&sb, "Uptime: %dh %dm %ds\n", (int)(up / 3600.0), (int)(up / 60.0) % 60,
                             (int)up % 60);
            kt_sb_printf(&sb, "Database: %s\n", kt_json_string(kt_json_get(st, "db_path"), "?"));
            kt_sb_printf(&sb, "Models enabled: %.0f\n", kt_json_number(kt_json_get(st, "models_enabled"), 0.0));
            kt_sb_printf(&sb, "Management API: available (v%.0f)\n",
                         kt_json_number(kt_json_get(st, "api_version"), 1.0));
        } else {
            kt_sb_append(&sb, "Management API: ");
            problem_text(p, arc, err, &sb);
            kt_sb_append(&sb, "\nOnly the /health state is shown.\n");
        }
        kt_json_free(st);
    }
    text = kt_sb_take(&sb);
    kt_dialog_set_text(d, text ? text : "");
    free(text);
    return d;
}

static kt_dialog *build_settings(kt_presenter *p)
{
    kt_sb sb;
    char *text;
    kt_dialog *d = new_dialog("settings", "kiko - Settings");
    if (!d) return NULL;
    kt_sb_init(&sb);
    kt_sb_printf(&sb, "kiko address: http://127.0.0.1:%d\n", p->port);
    kt_sb_printf(&sb, "Poll interval: %d ms\n", p->poll_interval_ms);
    kt_sb_printf(&sb, "Start command: %s\n", p->command_text);
    kt_sb_printf(&sb, "API token: %s (the token itself is never shown)\n",
                 p->token ? p->token_source : "not set");
    kt_sb_append(&sb, "\nSettings are read at start-up from the environment (KIKO_PORT, KIKO_API_TOKEN,\n"
                      "KIKO_TRAY_COMMAND on Windows).  Editing here is not available yet.\n");
    text = kt_sb_take(&sb);
    kt_dialog_set_text(d, text ? text : "");
    free(text);
    return d;
}

static kt_dialog *build_about(kt_presenter *p)
{
    kt_sb sb;
    char *text;
    kt_dialog *d = kt_dialog_new("about", "About kiko-tray");
    if (!d) return NULL;
    kt_sb_init(&sb);
    kt_sb_printf(&sb, "kiko-tray %s\n\nNative tray for kiko (model router).\n", p->version);
    kt_sb_append(&sb, "Author: Peter Kokosharov <peter.kokosharov@gmail.com>\nLicense: MIT\n");
    text = kt_sb_take(&sb);
    kt_dialog_set_text(d, text ? text : "");
    free(text);
    return d;
}

typedef struct { kt_presenter *p; char kind[16]; } dialog_job;
typedef struct { kt_presenter *p; kt_dialog *d; } ui_dialog;

static void ui_show_dialog(void *arg)
{
    ui_dialog *u = (ui_dialog *)arg;
    u->p->view.show_dialog(u->p->view.ctx, u->d);
    kt_dialog_free(u->d);
    free(u);
}

static void dialog_run(void *arg)
{
    dialog_job *j = (dialog_job *)arg;
    kt_presenter *p = j->p;
    kt_dialog *d = NULL;
    ui_dialog *u;

    if (strcmp(j->kind, KT_ID_STATUS) == 0) d = build_status(p);
    else if (strcmp(j->kind, KT_ID_LOGS) == 0) d = build_logs(p);
    else if (strcmp(j->kind, KT_ID_MODELS) == 0) d = build_models(p);
    else if (strcmp(j->kind, KT_ID_CLASSES) == 0) d = build_classes(p);
    else if (strcmp(j->kind, KT_ID_KEYS) == 0) d = build_keys(p);
    else if (strcmp(j->kind, KT_ID_COSTS) == 0) d = build_costs(p);
    else if (strcmp(j->kind, KT_ID_SETTINGS) == 0) d = build_settings(p);
    else if (strcmp(j->kind, KT_ID_ABOUT) == 0) d = build_about(p);
    if (d) {
        u = (ui_dialog *)calloc(1, sizeof *u);
        if (u) {
            u->p = p;
            u->d = d;
            post(p, ui_show_dialog, u);
        } else {
            kt_dialog_free(d);
        }
    }
    free(j);
}

static void open_dialog(kt_presenter *p, const char *kind)
{
    dialog_job *j = (dialog_job *)calloc(1, sizeof *j);
    if (!j) return;
    j->p = p;
    snprintf(j->kind, sizeof j->kind, "%s", kind);
    if (kt_worker_submit(p->worker, dialog_run, action_drop, j) != 0) free(j);
}

/* ---------------------------------------------------------------- set-class hook */

typedef struct { kt_presenter *p; char model[96]; char cls[40]; } class_job;

/* model = [A-Za-z0-9._:-]+ (model_chars = 1); class = [A-Z0-9_]+ (model_chars = 0), as in API-CONTRACT.md */
static int safe_chars(const char *s, int model_chars)
{
    size_t i;
    if (!s || !s[0]) return 0;
    for (i = 0; s[i]; i++) {
        char c = s[i];
        int upper = c >= 'A' && c <= 'Z';
        int digit = c >= '0' && c <= '9';
        int ok = upper || digit || c == '_';
        if (model_chars) ok = ok || (c >= 'a' && c <= 'z') || c == '-' || c == '.' || c == ':';
        if (!ok) return 0;
    }
    return 1;
}

static void class_run(void *arg)
{
    class_job *j = (class_job *)arg;
    char path[160], body[96], err[160], msg[256];
    kt_json *out;
    api_rc rc;
    kt_sb sb;
    char *s;

    snprintf(path, sizeof path, "/kiko/v1/models/%s/class", j->model);
    snprintf(body, sizeof body, "{\"class\":\"%s\"}", j->cls);
    rc = api_call(j->p, "POST", path, body, &out, err, sizeof err);
    if (rc == API_OK) {
        snprintf(msg, sizeof msg, "Model %s is now class %s", j->model, j->cls);
        kt_json_free(out);
    } else {
        kt_sb_init(&sb);
        problem_text(j->p, rc, err, &sb);
        s = kt_sb_take(&sb);
        snprintf(msg, sizeof msg, "%s", s ? s : "failed");
        free(s);
    }
    post_notify(j->p, msg);
    free(j);
}

int kt_presenter_set_model_class(kt_presenter *p, const char *model, const char *model_class)
{
    class_job *j;
    if (!safe_chars(model, 1) || !safe_chars(model_class, 0) || strspn(model, ".") == strlen(model)   /* "." and ".." */
        || strlen(model) >= sizeof j->model
        || strlen(model_class) >= sizeof j->cls)
        return -1;
    j = (class_job *)calloc(1, sizeof *j);
    if (!j) return -1;
    j->p = p;
    snprintf(j->model, sizeof j->model, "%s", model);
    snprintf(j->cls, sizeof j->cls, "%s", model_class);
    if (kt_worker_submit(p->worker, class_run, action_drop, j) != 0) { free(j); return -1; }
    return 0;
}

/* ---------------------------------------------------------------- Edit models (shared logic: kt_edit.c) */

typedef struct {
    kt_presenter *p;
    int           quiet;       /* a poll: no error text, no focus */
    int           focus;
    unsigned      gen;         /* edit_gen when the fetch started */
    api_rc        rc;
    char          err[160];
    kt_json      *models;      /* the whole reply objects */
    kt_json      *classes;
    kt_json      *backends;    /* NULL: an older kiko without /kiko/v1/backends */
} ui_edit_load;

static unsigned edit_gen_get(kt_presenter *p)
{
    unsigned g;
    kt_mutex_lock(&p->mu);
    g = p->edit_gen;
    kt_mutex_unlock(&p->mu);
    return g;
}

static void edit_gen_bump(kt_presenter *p)
{
    kt_mutex_lock(&p->mu);
    p->edit_gen++;
    kt_mutex_unlock(&p->mu);
}

static void edit_set_polling(kt_presenter *p, int on)
{
    kt_mutex_lock(&p->mu);
    p->edit_polling = on;
    kt_mutex_unlock(&p->mu);
}

static void edit_show(kt_presenter *p, int focus)
{
    if (p->edit_open && p->edit && p->view.show_models_edit) p->view.show_models_edit(p->view.ctx, p->edit, focus);
}

static void ui_edit_loaded(void *arg)
{
    ui_edit_load *u = (ui_edit_load *)arg;
    kt_presenter *p = u->p;

    if (p->edit && p->edit_open) {
        if (u->gen != edit_gen_get(p)) {
            /* a save started or ended after this fetch began: the data may predate it; the save's own reload follows */
        } else if (u->rc == API_OK) {
            if (!kt_edit_busy(p->edit)) {
                kt_edit_load(p->edit, kt_json_get(u->models, "models"), kt_json_get(u->classes, "classes"));
                if (u->backends) kt_edit_set_backends(p->edit, kt_json_get(u->backends, "backends"));
                if (kt_edit_dirty_count(p->edit) == 0 && !u->quiet) kt_edit_set_status(p->edit, "");
            }
            edit_show(p, u->focus);
        } else if (!u->quiet) {
            kt_sb sb;
            char *s;
            kt_sb_init(&sb);
            problem_text(p, u->rc, u->err, &sb);
            s = kt_sb_take(&sb);
            kt_edit_set_status(p->edit, s ? s : "Management API error");
            free(s);
            edit_show(p, u->focus);
        }
    }
    kt_json_free(u->models);
    kt_json_free(u->classes);
    kt_json_free(u->backends);
    free(u);
}

/* Fetches models and classes on the calling (worker or poll) thread and posts the result. */
static void edit_fetch(kt_presenter *p, int quiet, int focus)
{
    ui_edit_load *u = (ui_edit_load *)calloc(1, sizeof *u);
    char err2[160];
    if (!u) return;
    u->p = p;
    u->quiet = quiet;
    u->focus = focus;
    u->gen = edit_gen_get(p);
    u->rc = api_call(p, "GET", "/kiko/v1/models", NULL, &u->models, u->err, sizeof u->err);
    if (u->rc == API_OK) {
        api_rc rc2 = api_call(p, "GET", "/kiko/v1/classes", NULL, &u->classes, err2, sizeof err2);
        if (rc2 != API_OK) {
            u->rc = rc2;
            snprintf(u->err, sizeof u->err, "%s", err2);
        } else if (api_call(p, "GET", "/kiko/v1/backends", NULL, &u->backends, err2, sizeof err2) != API_OK) {
            u->backends = NULL;   /* an older kiko: the model dialog then offers no backend list */
        }
    }
    post(p, ui_edit_loaded, u);
}

static void edit_poll_refresh(kt_presenter *p)
{
    int on;
    kt_mutex_lock(&p->mu);
    on = p->edit_polling;
    kt_mutex_unlock(&p->mu);
    if (on) edit_fetch(p, 1, 0);
}

typedef struct { kt_presenter *p; int quiet; int focus; } edit_job;

static void edit_load_run(void *arg)
{
    edit_job *j = (edit_job *)arg;
    edit_fetch(j->p, j->quiet, j->focus);
    free(j);
}

static void edit_request_load(kt_presenter *p, int quiet, int focus)
{
    edit_job *j = (edit_job *)calloc(1, sizeof *j);
    if (!j) return;
    j->p = p;
    j->quiet = quiet;
    j->focus = focus;
    if (kt_worker_submit(p->worker, edit_load_run, action_drop, j) != 0) free(j);
}

static void edit_open_window(kt_presenter *p)
{
    if (!p->edit) p->edit = kt_edit_new();
    if (!p->edit) return;
    p->edit_open = 1;
    edit_set_polling(p, 1);
    edit_request_load(p, 0, 1);
}

typedef struct { kt_presenter *p; kt_edit_call *calls; int n; } save_job;

static void ui_edit_saved(void *arg)
{
    save_job *j = (save_job *)arg;
    kt_presenter *p = j->p;
    kt_edit_finish(p->edit, j->calls, j->n);
    edit_gen_bump(p);
    edit_show(p, 0);
    edit_request_load(p, 1, 0);   /* the server's truth: primary, status, anything the save changed */
    free(j->calls);
    free(j);
}

static void save_run(void *arg)
{
    save_job *j = (save_job *)arg;
    int i, stop = 0;
    char stop_text[200] = "";
    for (i = 0; i < j->n; i++) {
        kt_edit_call *c = &j->calls[i];
        kt_json *out = NULL;
        api_rc rc;
        if (c->err[0]) continue;   /* failed up front by the plan (too long to send) */
        if (!stop) {               /* the tray is closing: do not hold its exit for the remaining (up to 60 s) calls */
            kt_mutex_lock(&j->p->mu);
            if (j->p->stop) {
                stop = 1;
                snprintf(stop_text, sizeof stop_text, "not sent: the tray is closing");
            }
            kt_mutex_unlock(&j->p->mu);
        }
        if (stop) {
            snprintf(c->err, sizeof c->err, "%s", stop_text);
            continue;
        }
        c->attempted = 1;
        rc = api_call_t(j->p, "POST", c->path, c->body, &out, c->err, sizeof c->err,
                        c->is_roles ? KT_HTTP_TIMEOUT_MS : KT_ENABLE_TIMEOUT_MS);
        kt_json_free(out);
        if (rc == API_OK) {
            c->ok = 1;
            c->err[0] = '\0';
            continue;
        }
        {
            kt_sb sb;
            char *s;
            kt_sb_init(&sb);
            problem_text(j->p, rc, c->err, &sb);
            s = kt_sb_take(&sb);
            snprintf(c->err, sizeof c->err, "%s", s ? s : "failed");
            free(s);
        }
        if (rc == API_DOWN || rc == API_UNAUTH) {   /* every further call would fail the same way */
            stop = 1;
            snprintf(stop_text, sizeof stop_text, "%s", c->err);
        }
    }
    post(j->p, ui_edit_saved, j);
}

static void save_drop(void *arg)
{
    save_job *j = (save_job *)arg;
    free(j->calls);
    free(j);
}

static void ev_edit_enabled(void *ctx, int row, int on)
{
    kt_presenter *p = (kt_presenter *)ctx;
    if (!p->edit) return;
    kt_edit_set_enabled(p->edit, row, on);
    edit_show(p, 0);
}

static void ev_edit_role(void *ctx, int row, int cls, int on)
{
    kt_presenter *p = (kt_presenter *)ctx;
    if (!p->edit) return;
    kt_edit_set_role(p->edit, row, cls, on);   /* a refusal sets the status line; the re-show restores the check box */
    edit_show(p, 0);
}

static void ev_edit_cancel(void *ctx)
{
    kt_presenter *p = (kt_presenter *)ctx;
    if (!p->edit) return;
    kt_edit_cancel(p->edit);
    edit_show(p, 0);
}

static void ev_edit_closed(void *ctx)
{
    kt_presenter *p = (kt_presenter *)ctx;
    p->edit_open = 0;
    edit_set_polling(p, 0);
    if (p->edit) {
        kt_edit_cancel(p->edit);          /* closing without Save keeps the database unchanged */
        kt_edit_set_status(p->edit, "");
    }
}

static void ev_edit_save(void *ctx)
{
    kt_presenter *p = (kt_presenter *)ctx;
    save_job *j;
    if (!p->edit) return;
    j = (save_job *)calloc(1, sizeof *j);
    if (!j) return;
    j->p = p;
    j->calls = kt_edit_plan(p->edit, &j->n);
    if (!j->calls) { free(j); edit_show(p, 0); return; }   /* nothing to save, or a save is running */
    edit_gen_bump(p);
    edit_show(p, 0);   /* "Saving...", controls disabled */
    if (kt_worker_submit(p->worker, save_run, save_drop, j) != 0) {
        int i;
        for (i = 0; i < j->n; i++) snprintf(j->calls[i].err, sizeof j->calls[i].err, "not started");
        kt_edit_finish(p->edit, j->calls, j->n);
        edit_gen_bump(p);
        edit_show(p, 0);
        free(j->calls);
        free(j);
    }
}

/* ---------------------------------------------------------------- Edit models: Ping and key reference */

typedef struct {
    kt_presenter *p;
    char          name[96];
    kt_json      *reply;      /* HTTP 200: the ping result object */
    int           status;     /* else: HTTP status (0 = no answer) */
    char          code[48];
    char          msg[240];
} ping_job;

static void ui_ping_done(void *arg)
{
    ping_job *j = (ping_job *)arg;
    kt_presenter *p = j->p;
    if (p->edit) {
        kt_edit_ping_done(p->edit, j->name, j->reply, j->status, j->code, j->msg);
        edit_show(p, 0);
        if (p->edit_open) edit_request_load(p, 1, 0);   /* the stored values and the server's status */
    }
    kt_json_free(j->reply);
    free(j);
}

static void ping_run(void *arg)
{
    ping_job *j = (ping_job *)arg;
    kt_presenter *p = j->p;
    char path[160];
    kt_http_resp r;
    int rc, stop;

    kt_mutex_lock(&p->mu);
    stop = p->stop;
    kt_mutex_unlock(&p->mu);
    if (stop) {
        snprintf(j->msg, sizeof j->msg, "not sent: the tray is closing");
        post(p, ui_ping_done, j);
        return;
    }
    snprintf(path, sizeof path, "/kiko/v1/models/%s/ping", j->name);
    memset(&r, 0, sizeof r);
    rc = http_call_t(p, "POST", path, "{}", &r, KT_PING_TIMEOUT_MS);
    if (rc == KT_HTTP_ERR_CONNECT) {
        snprintf(j->msg, sizeof j->msg, "kiko is not running (nothing answers on 127.0.0.1:%d)", p->port);
    } else if (rc != 0) {
        snprintf(j->msg, sizeof j->msg, "network error %d (no answer within %d s)", rc, KT_PING_TIMEOUT_MS / 1000);
    } else {
        kt_json *js = kt_json_parse(r.body, r.body_len);
        if (r.status == 200 && js && kt_json_get(js, "ok")) {
            j->reply = js;
            js = NULL;
        } else {
            const kt_json *err = kt_json_get(js, "error");
            j->status = r.status;
            snprintf(j->code, sizeof j->code, "%s", kt_json_string(kt_json_get(err, "code"), ""));
            if (r.status == 401 || r.status == 403)
                snprintf(j->msg, sizeof j->msg, "the management API refused the token (token source: %s)",
                         p->token_source);
            else
                snprintf(j->msg, sizeof j->msg, "%s", kt_json_string(kt_json_get(err, "message"), ""));
            if (!j->msg[0]) snprintf(j->msg, sizeof j->msg, "HTTP %d", r.status);
        }
        kt_json_free(js);
        kt_http_resp_free(&r);
    }
    post(p, ui_ping_done, j);
}

static void ping_drop(void *arg) { free(arg); }

/* 1 = the ping was queued */
static int ping_start(kt_presenter *p, int row)
{
    ping_job *j;
    const char *name = kt_edit_model_name(p->edit, row);
    if (!name[0] || strlen(name) >= sizeof j->name || kt_edit_set_pinging(p->edit, row) != 0) return 0;
    j = (ping_job *)calloc(1, sizeof *j);
    if (!j) {
        kt_edit_ping_done(p->edit, name, NULL, 0, "", "out of memory");
        return 0;
    }
    j->p = p;
    snprintf(j->name, sizeof j->name, "%s", name);
    if (kt_worker_submit(p->ping_worker, ping_run, ping_drop, j) != 0) {
        kt_edit_ping_done(p->edit, j->name, NULL, 0, "", "not started");
        free(j);
        return 0;
    }
    return 1;
}

static void ev_edit_ping(void *ctx, int row)
{
    kt_presenter *p = (kt_presenter *)ctx;
    int i, n = 0;
    if (!p->edit) return;
    if (row >= 0) {
        ping_start(p, row);
    } else {
        for (i = 0; i < kt_edit_nmodels(p->edit); i++)
            if (!kt_edit_pinging(p->edit, i)) n += ping_start(p, i);
        if (n > 0) {
            char buf[96];
            snprintf(buf, sizeof buf, "pinging %d model%s, one after the other (up to 40 s each)...", n, n == 1 ? "" : "s");
            kt_edit_set_status(p->edit, buf);
        }
    }
    edit_show(p, 0);
}

typedef struct {
    kt_presenter *p;
    char          name[96];
    char          path[192];
    char          body[160];
    int           ok;
    int           present;
    char          msg[240];
} keyref_job;

static void ui_keyref_done(void *arg)
{
    keyref_job *j = (keyref_job *)arg;
    kt_presenter *p = j->p;
    if (p->edit) {
        char buf[360];
        if (j->ok) snprintf(buf, sizeof buf, "%s: key reference set%s", j->name, j->present ? "" : " (no key found under that name yet)");
        else snprintf(buf, sizeof buf, "%s: key reference not set - %s", j->name, j->msg);
        kt_edit_set_status(p->edit, buf);
        edit_show(p, 0);
        if (p->edit_open) edit_request_load(p, 1, 0);
    }
    free(j);
}

static void keyref_run(void *arg)
{
    keyref_job *j = (keyref_job *)arg;
    kt_json *out = NULL;
    api_rc rc = api_call_t(j->p, "POST", j->path, j->body, &out, j->msg, sizeof j->msg, KT_KEYREF_TIMEOUT_MS);
    if (rc == API_OK) {
        j->ok = 1;
        j->present = kt_json_bool(kt_json_get(out, "key_present"), 0);
    } else if (rc != API_ERROR || !j->msg[0]) {
        kt_sb sb;
        char *s;
        kt_sb_init(&sb);
        problem_text(j->p, rc, j->msg, &sb);
        s = kt_sb_take(&sb);
        snprintf(j->msg, sizeof j->msg, "%s", s ? s : "failed");
        free(s);
    }
    kt_json_free(out);
    post(j->p, ui_keyref_done, j);
}

static void ev_edit_key_ref(void *ctx, int row, const char *text)
{
    kt_presenter *p = (kt_presenter *)ctx;
    keyref_job *j;
    char norm[96], err[160], buf[320];
    const char *name;
    if (!p->edit) return;
    name = kt_edit_model_name(p->edit, row);
    if (!name[0]) return;
    if (kt_edit_check_key_ref(text, norm, sizeof norm, err, sizeof err) != 0) {
        snprintf(buf, sizeof buf, "%s: %s", name, err);
        kt_edit_set_status(p->edit, buf);
        edit_show(p, 0);
        return;
    }
    if (strcmp(norm, kt_edit_key_ref(p->edit, row)) == 0) return;   /* unchanged: nothing to send */
    j = (keyref_job *)calloc(1, sizeof *j);
    if (!j) return;
    j->p = p;
    if (snprintf(j->name, sizeof j->name, "%s", name) >= (int)sizeof j->name
        || snprintf(j->path, sizeof j->path, "/kiko/v1/models/%s/key_ref", name) >= (int)sizeof j->path) {
        free(j);
        return;
    }
    snprintf(j->body, sizeof j->body, "{\"key_ref\":\"%s\"}", norm);   /* norm = [A-Za-z0-9_:] only */
    snprintf(buf, sizeof buf, "%s: setting the key reference...", name);
    kt_edit_set_status(p->edit, buf);
    edit_show(p, 0);
    if (kt_worker_submit(p->worker, keyref_run, action_drop, j) != 0) free(j);
}

/* ---------------------------------------------------------------- model dialog: Add / Edit / Delete (kt_model_ops.c) */

typedef struct {
    kt_presenter *p;
    kt_mr_kind    kind;
    kt_model_form now, before;
    int           has_before;
    int           force;
    char          name[96];
    char          ref[112];
    kt_mops_out   out;
} model_job;

static void model_answer(kt_presenter *p, const model_job *j)
{
    kt_model_result r;
    memset(&r, 0, sizeof r);
    r.kind = j->kind;
    r.ok = j->out.ok;
    r.name = j->out.name[0] ? j->out.name : j->name;
    r.code = j->out.code;
    r.message = j->out.message;
    r.key_ref = j->ref;
    r.key_present = j->out.key_present;
    if (p->view.model_done) p->view.model_done(p->view.ctx, &r);
}

static void ui_model_done(void *arg)
{
    model_job *j = (model_job *)arg;
    kt_presenter *p = j->p;
    if (j->kind != KT_MR_KEY) {
        p->model_busy = 0;
        if (p->edit && (j->out.ok || strcmp(j->out.code, "last_of_role") != 0)) {
            kt_edit_set_status(p->edit, j->out.message);
            edit_show(p, 0);
        }
        if (p->edit_open && (j->out.ok || j->out.saved)) edit_request_load(p, 1, 0);   /* the server's truth */
    }
    model_answer(p, j);
    free(j);
}

static void model_run(void *arg)
{
    model_job *j = (model_job *)arg;
    kt_mops_ctx c;
    c.http = j->p->http;
    c.port = j->p->port;
    c.token = j->p->token;
    c.token_source = j->p->token_source;
    if (j->kind == KT_MR_SAVE) kt_mops_save(&c, &j->now, j->has_before ? &j->before : NULL, &j->out);
    else if (j->kind == KT_MR_DELETE) kt_mops_delete(&c, j->name, j->force, &j->out);
    else kt_mops_key(&c, j->ref, &j->out);
    post(j->p, ui_model_done, j);
}

/* A refusal before anything is sent: answered at once, on the UI thread. */
static void model_refuse(kt_presenter *p, model_job *j, const char *why)
{
    snprintf(j->out.message, sizeof j->out.message, "%s", why);
    model_answer(p, j);
    free(j);
}

static void model_submit(kt_presenter *p, model_job *j)
{
    char err[300];
    if (j->kind != KT_MR_KEY) {
        if (p->model_busy) { model_refuse(p, j, "Please wait: the last change is still being saved."); return; }
        if (p->edit && kt_edit_dirty_count(p->edit) > 0) {
            model_refuse(p, j, "First save or cancel the changes in the table (Save changes / Cancel).");
            return;
        }
        if (j->kind == KT_MR_SAVE && kt_mf_validate(&j->now, p->edit, err, sizeof err) != KT_MF_OK) {
            model_refuse(p, j, err);
            return;
        }
        p->model_busy = 1;
    }
    if (kt_worker_submit(p->worker, model_run, action_drop, j) != 0) {
        if (j->kind != KT_MR_KEY) p->model_busy = 0;
        model_refuse(p, j, "could not start (the tray is closing)");
    }
}

static model_job *model_job_new(kt_presenter *p, kt_mr_kind kind)
{
    model_job *j = p->view.model_done ? (model_job *)calloc(1, sizeof *j) : NULL;
    if (!j) return NULL;
    j->p = p;
    j->kind = kind;
    return j;
}

static void ev_model_save(void *ctx, const kt_model_form *now, const kt_model_form *before)
{
    kt_presenter *p = (kt_presenter *)ctx;
    model_job *j = now ? model_job_new(p, KT_MR_SAVE) : NULL;
    if (!j) return;
    j->now = *now;
    if (before) { j->before = *before; j->has_before = 1; }
    snprintf(j->name, sizeof j->name, "%s", now->alias);
    model_submit(p, j);
}

static void ev_model_delete(void *ctx, const char *name, int force)
{
    kt_presenter *p = (kt_presenter *)ctx;
    model_job *j = name ? model_job_new(p, KT_MR_DELETE) : NULL;
    if (!j) return;
    snprintf(j->name, sizeof j->name, "%s", name);
    j->force = force ? 1 : 0;
    model_submit(p, j);
}

static void ev_model_key_check(void *ctx, const char *key_ref)
{
    kt_presenter *p = (kt_presenter *)ctx;
    model_job *j = key_ref ? model_job_new(p, KT_MR_KEY) : NULL;
    if (!j) return;
    snprintf(j->ref, sizeof j->ref, "%s", key_ref);
    model_submit(p, j);
}

/* ---------------------------------------------------------------- Providers (kt_backend_form.c / kt_backend_ops.c) */

typedef struct {
    kt_presenter *p;
    kt_prov_kind  kind;
    kt_bk_form    now, before;
    int           has_before;
    int           flag;          /* DELETE: disable the models; START / STOP: unused */
    char          name[48];
    kt_bops_out   out;
    kt_bklist    *list;          /* the reloaded list (NULL = the reload failed) */
} prov_job;

static void prov_drop(void *arg)
{
    prov_job *j = (prov_job *)arg;
    if (j) kt_bk_list_free(j->list);
    free(j);
}

static void prov_show(kt_presenter *p, int focus)
{
    if (p->view.show_providers) p->view.show_providers(p->view.ctx, p->bk, p->bk_status, focus);
}

static void prov_answer(kt_presenter *p, const prov_job *j)
{
    kt_prov_result r;
    memset(&r, 0, sizeof r);
    r.kind = j->kind;
    r.ok = j->out.ok;
    r.name = j->out.name[0] ? j->out.name : j->name;
    r.code = j->out.code;
    r.message = j->out.message;
    r.test_ok = j->out.test_ok;
    r.test_ms = j->out.test_ms;
    r.upstream_models = j->out.upstream_models;
    if (p->view.providers_done) p->view.providers_done(p->view.ctx, &r);
}

static void ui_prov_done(void *arg)
{
    prov_job *j = (prov_job *)arg;
    kt_presenter *p = j->p;
    p->prov_busy = 0;
    if (j->list) {
        kt_bk_list_free(p->bk);
        p->bk = j->list;
        j->list = NULL;
    }
    if (j->kind == KT_PR_LIST) snprintf(p->bk_status, sizeof p->bk_status, "%s", j->out.message);
    else if (j->out.message[0]) snprintf(p->bk_status, sizeof p->bk_status, "%s", j->out.message);
    if (p->prov_open) prov_show(p, 0);
    if (j->kind != KT_PR_LIST) prov_answer(p, j);
    prov_drop(j);
}

static void prov_run(void *arg)
{
    prov_job *j = (prov_job *)arg;
    kt_mops_ctx c;
    kt_bops_out lo;
    c.http = j->p->http;
    c.port = j->p->port;
    c.token = j->p->token;
    c.token_source = j->p->token_source;
    switch (j->kind) {
    case KT_PR_SAVE: kt_bops_save(&c, &j->now, j->has_before ? &j->before : NULL, NULL, &j->out); break;
    case KT_PR_DELETE: kt_bops_delete(&c, j->name, j->flag, &j->out); break;
    case KT_PR_TEST: kt_bops_test(&c, j->name, &j->out); break;
    case KT_PR_START: kt_bops_action(&c, j->name, 1, &j->out); break;
    case KT_PR_STOP: kt_bops_action(&c, j->name, 0, &j->out); break;
    default: break;
    }
    if (j->kind == KT_PR_LIST || j->out.ok) {
        kt_bops_list(&c, &j->list, &lo);          /* kiko's truth after every call that changed something */
        if (j->kind == KT_PR_LIST) j->out = lo;
    }
    post(j->p, ui_prov_done, j);
}

/* A refusal before anything is sent: answered at once, on the UI thread. */
static void prov_refuse(kt_presenter *p, prov_job *j, const char *code, const char *why)
{
    snprintf(j->out.code, sizeof j->out.code, "%s", code);
    snprintf(j->out.message, sizeof j->out.message, "%s", why);
    prov_answer(p, j);
    prov_drop(j);
}

static void prov_submit(kt_presenter *p, prov_job *j)
{
    char err[300];
    if (p->prov_busy) { prov_refuse(p, j, "busy", "Please wait: the last call is still running."); return; }
    if (j->kind == KT_PR_SAVE && kt_bk_validate(&j->now, j->has_before ? NULL : p->bk, err, sizeof err) != KT_BK_OK) {
        char msg[400];
        snprintf(msg, sizeof msg, "Not %s: %s", j->has_before ? "saved" : "added", err);
        prov_refuse(p, j, "invalid", msg);
        return;
    }
    p->prov_busy = 1;
    if (kt_worker_submit(p->worker, prov_run, prov_drop, j) != 0) {
        p->prov_busy = 0;
        prov_refuse(p, j, "closing", "could not start (the tray is closing)");
    }
}

static prov_job *prov_job_new(kt_presenter *p, kt_prov_kind kind)
{
    prov_job *j = p->view.providers_done ? (prov_job *)calloc(1, sizeof *j) : NULL;
    if (!j) return NULL;
    j->p = p;
    j->kind = kind;
    return j;
}

static void prov_open_window(kt_presenter *p)
{
    prov_job *j;
    p->prov_open = 1;
    if (!p->bk_status[0]) snprintf(p->bk_status, sizeof p->bk_status, "loading...");
    prov_show(p, 1);
    if (p->prov_busy || !(j = prov_job_new(p, KT_PR_LIST))) return;
    p->prov_busy = 1;
    if (kt_worker_submit(p->worker, prov_run, prov_drop, j) != 0) { p->prov_busy = 0; prov_drop(j); }
}

static void ev_prov_refresh(void *ctx)
{
    kt_presenter *p = (kt_presenter *)ctx;
    prov_job *j;
    if (p->prov_busy || !(j = prov_job_new(p, KT_PR_LIST))) return;
    snprintf(p->bk_status, sizeof p->bk_status, "loading...");
    prov_show(p, 0);
    p->prov_busy = 1;
    if (kt_worker_submit(p->worker, prov_run, prov_drop, j) != 0) { p->prov_busy = 0; prov_drop(j); }
}

static void ev_prov_save(void *ctx, const kt_bk_form *now, const kt_bk_form *before)
{
    kt_presenter *p = (kt_presenter *)ctx;
    prov_job *j = now ? prov_job_new(p, KT_PR_SAVE) : NULL;
    if (!j) return;
    j->now = *now;
    if (before) { j->before = *before; j->has_before = 1; }
    snprintf(j->name, sizeof j->name, "%s", now->name);
    prov_submit(p, j);
}

static void ev_prov_delete(void *ctx, const char *name, int disable_models)
{
    kt_presenter *p = (kt_presenter *)ctx;
    prov_job *j = name ? prov_job_new(p, KT_PR_DELETE) : NULL;
    if (!j) return;
    snprintf(j->name, sizeof j->name, "%s", name);
    j->flag = disable_models ? 1 : 0;
    prov_submit(p, j);
}

static void ev_prov_test(void *ctx, const char *name)
{
    kt_presenter *p = (kt_presenter *)ctx;
    prov_job *j = name ? prov_job_new(p, KT_PR_TEST) : NULL;
    if (!j) return;
    snprintf(j->name, sizeof j->name, "%s", name);
    if (!p->prov_busy) {
        snprintf(p->bk_status, sizeof p->bk_status, "testing %s ...", name);
        prov_show(p, 0);
    }
    prov_submit(p, j);
}

static void ev_prov_action(void *ctx, const char *name, int start)
{
    kt_presenter *p = (kt_presenter *)ctx;
    prov_job *j = name ? prov_job_new(p, start ? KT_PR_START : KT_PR_STOP) : NULL;
    if (!j) return;
    snprintf(j->name, sizeof j->name, "%s", name);
    prov_submit(p, j);
}

static void ev_prov_closed(void *ctx) { ((kt_presenter *)ctx)->prov_open = 0; }

/* ---------------------------------------------------------------- Export / Import */

typedef struct {
    kt_presenter *p;
    kt_ex_action  action;
    char          fmt[16];
    char         *data;       /* request body (PREVIEW / APPLY) */
    int           retarget, prune;
    int           ok;
    int           can_apply;
    char          msg[400];
    char         *text;
    char         *out;        /* EXPORT: the file */
    size_t        outlen;
} ex_job;

static void ex_free(ex_job *j)
{
    free(j->data);
    free(j->text);
    free(j->out);
    free(j);
}

static void ex_drop(void *arg) { ex_free((ex_job *)arg); }

static void ui_exchange_done(void *arg)
{
    ex_job *j = (ex_job *)arg;
    kt_presenter *p = j->p;
    kt_exchange_result r;
    memset(&r, 0, sizeof r);
    r.action = j->action;
    r.ok = j->ok;
    r.message = j->msg;
    r.text = j->text ? j->text : "";
    r.data = j->out ? j->out : "";
    r.len = j->outlen;
    r.can_apply = j->can_apply;
    if (p->view.exchange_done) p->view.exchange_done(p->view.ctx, &r);
    if (j->action == KT_EX_APPLY && j->ok && p->edit_open) edit_request_load(p, 1, 0);
    ex_free(j);
}

static void ex_problem(ex_job *j, api_rc rc, const char *err)
{
    kt_sb sb;
    char *s;
    kt_sb_init(&sb);
    problem_text(j->p, rc, err, &sb);
    s = kt_sb_take(&sb);
    snprintf(j->msg, sizeof j->msg, "%s", s ? s : "failed");
    free(s);
}

static void exchange_run(void *arg)
{
    ex_job *j = (ex_job *)arg;
    kt_presenter *p = j->p;
    char path[160], err[200] = "";
    kt_http_resp r;
    kt_json *js = NULL;
    int rc;

    memset(&r, 0, sizeof r);
    if (j->action == KT_EX_EXPORT) {
        snprintf(path, sizeof path, "/kiko/v1/export?format=%s", j->fmt);
        rc = http_call_t(p, "GET", path, NULL, &r, KT_EXPORT_TIMEOUT_MS);
        if (rc == 0 && r.status == 200) {
            j->out = r.body;
            j->outlen = r.body_len;
            r.body = NULL;
            j->ok = 1;
            snprintf(j->msg, sizeof j->msg, "%lu bytes exported", (unsigned long)j->outlen);
        } else if (rc == KT_HTTP_ERR_CONNECT) {
            ex_problem(j, API_DOWN, "");
        } else if (rc != 0) {
            snprintf(err, sizeof err, "network error %d", rc);
            ex_problem(j, API_ERROR, err);
        } else {
            js = kt_json_parse(r.body, r.body_len);
            snprintf(err, sizeof err, "%s", kt_json_string(kt_json_get(kt_json_get(js, "error"), "message"), ""));
            if (!err[0]) snprintf(err, sizeof err, "HTTP %d", r.status);
            ex_problem(j, (r.status == 401 || r.status == 403) ? API_UNAUTH : API_ERROR, err);
        }
    } else if (j->action == KT_EX_DOCTOR) {
        api_rc arc = api_call_t(p, "GET", "/kiko/v1/doctor", NULL, &js, err, sizeof err, KT_DOCTOR_TIMEOUT_MS);
        if (arc == API_OK) {
            j->text = kt_exchange_render_doctor(js);
            j->ok = j->text != NULL;
            snprintf(j->msg, sizeof j->msg, "done");
        } else {
            ex_problem(j, arc, err);
        }
    } else {
        int dry = j->action == KT_EX_PREVIEW;
        kt_exchange_import_path(path, sizeof path, j->fmt, dry, j->retarget, j->prune);
        rc = http_call_t(p, "POST", path, j->data ? j->data : "", &r, KT_IMPORT_TIMEOUT_MS);
        if (rc == 0) js = kt_json_parse(r.body, r.body_len);
        if (rc == 0 && (r.status == 200 || r.status == 400) && kt_json_get(js, "errors")) {
            /* a refusal (400) carries the same report: its errors go into the same list */
            int errors = kt_json_count(kt_json_get(js, "errors")) > 0;
            j->text = kt_exchange_render_diff(js);
            j->ok = !errors && j->text != NULL;
            if (dry) {
                j->can_apply = kt_exchange_can_apply(js, j->prune);
                snprintf(j->msg, sizeof j->msg, "%s", j->can_apply ? "check the list, then Apply"
                         : (errors ? "fix the errors" : "nothing to apply"));
            } else {
                snprintf(j->msg, sizeof j->msg, "%s", errors ? "import failed - nothing was written"
                         : "imported; new models are disabled - enable them in Edit models (the model is pinged first)");
            }
        } else if (rc == KT_HTTP_ERR_CONNECT) {
            ex_problem(j, API_DOWN, "");
        } else if (rc != 0) {
            snprintf(err, sizeof err, "network error %d", rc);
            ex_problem(j, API_ERROR, err);
        } else {
            snprintf(err, sizeof err, "%s", kt_json_string(kt_json_get(kt_json_get(js, "error"), "message"), ""));
            if (!err[0]) snprintf(err, sizeof err, "HTTP %d", r.status);
            ex_problem(j, (r.status == 401 || r.status == 403) ? API_UNAUTH
                          : (r.status == 404 || r.status == 405) ? API_UNAVAILABLE : API_ERROR, err);
        }
    }
    kt_json_free(js);
    kt_http_resp_free(&r);
    post(p, ui_exchange_done, j);
}

static void ev_exchange(void *ctx, const kt_exchange_req *req)
{
    kt_presenter *p = (kt_presenter *)ctx;
    ex_job *j;
    if (!req || !p->view.exchange_done) return;
    j = (ex_job *)calloc(1, sizeof *j);
    if (!j) return;
    j->p = p;
    j->action = req->action;
    j->retarget = req->retarget;
    j->prune = req->prune;
    if (req->action != KT_EX_DOCTOR) {
        if (kt_exchange_format_index(req->fmt) < 0) {
            snprintf(j->msg, sizeof j->msg, "unknown format");
            post(p, ui_exchange_done, j);
            return;
        }
        snprintf(j->fmt, sizeof j->fmt, "%s", req->fmt);
    }
    if (req->action == KT_EX_PREVIEW || req->action == KT_EX_APPLY) {
        if (!req->data || req->len == 0 || memchr(req->data, '\0', req->len)) {
            snprintf(j->msg, sizeof j->msg, "%s", req->len ? "this is not a text file" : "the file is empty");
            post(p, ui_exchange_done, j);
            return;
        }
        j->data = (char *)malloc(req->len + 1);
        if (!j->data) { ex_free(j); return; }
        memcpy(j->data, req->data, req->len);
        j->data[req->len] = '\0';
    }
    if (kt_worker_submit(p->worker, exchange_run, ex_drop, j) != 0) {
        free(j->data);
        j->data = NULL;
        snprintf(j->msg, sizeof j->msg, "not started");
        post(p, ui_exchange_done, j);   /* the view leaves its busy state */
    }
}

/* ---------------------------------------------------------------- events: view -> presenter */

static void ev_menu_item(void *ctx, const char *id)
{
    kt_presenter *p = (kt_presenter *)ctx;
    if (!id || !id[0]) return;
    if (strcmp(id, KT_ID_START) == 0) start_action(p, KT_ACT_START);
    else if (strcmp(id, KT_ID_STOP) == 0) start_action(p, KT_ACT_STOP);
    else if (strcmp(id, KT_ID_RESTART) == 0) start_action(p, KT_ACT_RESTART);
    else if (strcmp(id, KT_ID_QUIT) == 0) p->view.quit(p->view.ctx);   /* leaves kiko running */
    else if (strcmp(id, KT_ID_MODELS) == 0 && p->view.show_models_edit) edit_open_window(p);
    else if (strcmp(id, KT_ID_PROVIDERS) == 0 && p->view.show_providers) prov_open_window(p);
    else if (strcmp(id, KT_ID_EXCHANGE) == 0 && p->view.show_exchange) p->view.show_exchange(p->view.ctx);
    else open_dialog(p, id);   /* unknown ids are ignored by dialog_run */
}

static void ev_default_action(void *ctx) { open_dialog((kt_presenter *)ctx, KT_ID_STATUS); }

static void ev_dialog_button(void *ctx, const char *kind, const char *button_id)
{
    kt_presenter *p = (kt_presenter *)ctx;
    if (!kind || !button_id) return;
    if (strcmp(button_id, "refresh") == 0 && strcmp(kind, KT_ID_MODELS) == 0 && p->view.show_models_edit)
        edit_request_load(p, 0, 0);
    else if (strcmp(button_id, "refresh") == 0) open_dialog(p, kind);
    else if (strcmp(button_id, "open_keystore") == 0) p->view.open_key_store(p->view.ctx);
}

static void ev_dialog_closed(void *ctx, const char *kind) { (void)ctx; (void)kind; }

const kt_events *kt_presenter_events(kt_presenter *p) { return &p->events; }

/* ---------------------------------------------------------------- lifecycle */

kt_presenter *kt_presenter_new(const kt_view *view, const kt_host *host, const kt_config *cfg)
{
    kt_presenter *p;
    if (!view || !cfg || !view->post_to_ui || !view->set_state || !view->set_menu || !view->show_dialog
        || !view->notify || !view->quit || !view->bind)
        return NULL;
    p = (kt_presenter *)calloc(1, sizeof *p);
    if (!p) return NULL;
    p->view = *view;
    if (host) p->host = *host;
    p->port = cfg->port > 0 ? cfg->port : 4000;
    p->token = cfg->api_token && cfg->api_token[0] ? kt_strdup(cfg->api_token) : NULL;
    p->token_source = kt_strdup(cfg->token_source ? cfg->token_source : "none");
    p->command_text = kt_strdup(cfg->command_text ? cfg->command_text : "(not configured)");
    p->version = kt_strdup(cfg->version ? cfg->version : "0");
    p->poll_interval_ms = cfg->poll_interval_ms > 0 ? cfg->poll_interval_ms : 5000;
    p->start_grace_ms = cfg->start_grace_ms > 0 ? cfg->start_grace_ms : 30000;
    p->http = cfg->http ? cfg->http : kt_http_request;
    p->state = KT_STATE_STARTING;
    snprintf(p->tooltip, sizeof p->tooltip, "KIKO: checking...");
    p->events.ctx = p;
    p->events.on_menu_item = ev_menu_item;
    p->events.on_default_action = ev_default_action;
    p->events.on_dialog_button = ev_dialog_button;
    p->events.on_dialog_closed = ev_dialog_closed;
    p->events.on_edit_enabled = ev_edit_enabled;
    p->events.on_edit_role = ev_edit_role;
    p->events.on_edit_save = ev_edit_save;
    p->events.on_edit_cancel = ev_edit_cancel;
    p->events.on_edit_closed = ev_edit_closed;
    p->events.on_edit_ping = ev_edit_ping;
    p->events.on_edit_key_ref = ev_edit_key_ref;
    p->events.on_exchange = ev_exchange;
    p->events.on_model_save = ev_model_save;
    p->events.on_model_delete = ev_model_delete;
    p->events.on_model_key_check = ev_model_key_check;
    p->events.on_prov_refresh = ev_prov_refresh;
    p->events.on_prov_save = ev_prov_save;
    p->events.on_prov_delete = ev_prov_delete;
    p->events.on_prov_test = ev_prov_test;
    p->events.on_prov_action = ev_prov_action;
    p->events.on_prov_closed = ev_prov_closed;
    kt_mutex_init(&p->mu);
    kt_cond_init(&p->poll_wake);
    kt_net_startup();
    p->worker = kt_worker_new();
    p->ping_worker = kt_worker_new();
    if (!p->worker || !p->ping_worker || !p->token_source || !p->command_text || !p->version) {
        kt_presenter_free(p);
        return NULL;
    }
    return p;
}

int kt_presenter_start(kt_presenter *p)
{
    p->view.bind(p->view.ctx, &p->events);
    p->view.set_state(p->view.ctx, p->state, p->tooltip);
    rebuild_menu(p);
    if (kt_thread_start(&p->poll_th, poll_thread_main, p) != 0) return -1;
    p->poll_started = 1;
    return 0;
}

void kt_presenter_stop(kt_presenter *p)
{
    if (!p) return;
    kt_mutex_lock(&p->mu);
    p->stop = 1;
    kt_cond_broadcast(&p->poll_wake);
    kt_mutex_unlock(&p->mu);
    if (p->poll_started) {
        kt_thread_join(&p->poll_th);
        p->poll_started = 0;
    }
}

void kt_presenter_free(kt_presenter *p)
{
    if (!p) return;
    kt_presenter_stop(p);
    kt_worker_free(p->ping_worker);   /* drops queued pings; a running one ends within its timeout */
    kt_worker_free(p->worker);
    kt_edit_free(p->edit);
    kt_bk_list_free(p->bk);
    kt_cond_destroy(&p->poll_wake);
    kt_mutex_destroy(&p->mu);
    if (p->token) kt_secure_zero(p->token, strlen(p->token));
    free(p->token);
    free(p->token_source);
    free(p->command_text);
    free(p->version);
    free(p);
}

int kt_presenter_wait_idle(kt_presenter *p, unsigned timeout_ms)
{
    return kt_worker_wait_idle(p->ping_worker, timeout_ms) || kt_worker_wait_idle(p->worker, timeout_ms);
}

kt_state kt_presenter_state(kt_presenter *p) { return p->state; }
