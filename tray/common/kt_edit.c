/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5, claude-opus-5-5
 */
#include "kt_edit.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "kt_json.h"
#include "kt_util.h"

typedef struct {
    char  *name;
    char  *status, *context, *maxout;
    int    enabled0, enabled;
    char **roles0;          /* stored roles (class names), primary first */
    int    nroles0;
    unsigned char *sel;     /* nclasses flags: the current selection */
    char  *text;            /* cached roles text */
} row_t;

struct kt_edit {
    char  **classes;
    int     nclasses;
    row_t  *rows;
    int     nrows;
    char   *status;
    int     busy;
};

/* ---------------------------------------------------------------- helpers */

/* model = [A-Za-z0-9._:-]+ (model_chars = 1); class = [A-Z0-9_]+ (model_chars = 0), as in API-CONTRACT.md */
static int safe_name(const char *s, int model_chars)
{
    size_t i;
    if (!s || !s[0]) return 0;
    for (i = 0; s[i]; i++) {
        char c = s[i];
        int ok = (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_';
        if (model_chars) ok = ok || (c >= 'a' && c <= 'z') || c == '-' || c == '.' || c == ':';
        if (!ok) return 0;
    }
    if (model_chars && strspn(s, ".") == strlen(s)) return 0;   /* "." and ".." */
    return 1;
}

static int class_index(const kt_edit *e, const char *name)
{
    int i;
    for (i = 0; i < e->nclasses; i++)
        if (strcmp(e->classes[i], name) == 0) return i;
    return -1;
}

static int add_class(kt_edit *e, const char *name)
{
    char **n;
    int c;
    if (!safe_name(name, 0)) return -1;
    c = class_index(e, name);
    if (c >= 0) return c;
    n = (char **)realloc(e->classes, (size_t)(e->nclasses + 1) * sizeof *n);
    if (!n) return -1;
    e->classes = n;
    n[e->nclasses] = kt_strdup(name);
    if (!n[e->nclasses]) return -1;
    return e->nclasses++;
}

static void row_free(row_t *r)
{
    int i;
    for (i = 0; i < r->nroles0; i++) free(r->roles0[i]);
    free(r->roles0);
    free(r->name); free(r->status); free(r->context); free(r->maxout); free(r->sel); free(r->text);
    memset(r, 0, sizeof *r);
}

static void classes_free(kt_edit *e)
{
    int i;
    for (i = 0; i < e->nclasses; i++) free(e->classes[i]);
    free(e->classes);
    e->classes = NULL;
    e->nclasses = 0;
}

static int stored_has(const row_t *r, const char *cls)
{
    int i;
    for (i = 0; i < r->nroles0; i++)
        if (strcmp(r->roles0[i], cls) == 0) return 1;
    return 0;
}

/* index of the primary class of the current selection, -1 when nothing is selected */
static int primary_idx(const kt_edit *e, const row_t *r)
{
    int i, c;
    for (i = 0; i < r->nroles0; i++) {   /* the stored primary while selected, else the first remaining stored role */
        c = class_index(e, r->roles0[i]);
        if (c >= 0 && r->sel[c]) return c;
    }
    for (c = 0; c < e->nclasses; c++)    /* else the first selected in class order */
        if (r->sel[c]) return c;
    return -1;
}

static int sel_count(const kt_edit *e, const row_t *r)
{
    int c, n = 0;
    for (c = 0; c < e->nclasses; c++) n += r->sel[c] ? 1 : 0;
    return n;
}

static int roles_dirty(const kt_edit *e, const row_t *r)
{
    int c;
    for (c = 0; c < e->nclasses; c++)
        if ((r->sel[c] ? 1 : 0) != stored_has(r, e->classes[c])) return 1;
    return 0;
}

static int dirty_of(const kt_edit *e, const row_t *r) { return roles_dirty(e, r) || r->enabled != r->enabled0; }

static void refresh_text(const kt_edit *e, row_t *r)
{
    kt_sb sb;
    int c, p = primary_idx(e, r), first = 1;
    kt_sb_init(&sb);
    if (p >= 0) { kt_sb_append(&sb, e->classes[p]); first = 0; }
    for (c = 0; c < e->nclasses; c++) {
        if (!r->sel[c] || c == p) continue;
        if (!first) kt_sb_append(&sb, ", ");
        kt_sb_append(&sb, e->classes[c]);
        first = 0;
    }
    free(r->text);
    r->text = kt_sb_take(&sb);
}

static void set_status(kt_edit *e, const char *s)
{
    char *d = kt_strdup(s ? s : "");
    if (!d) return;
    free(e->status);
    e->status = d;
}

static void pending_status(kt_edit *e)
{
    int n = kt_edit_dirty_count(e);
    char buf[64];
    if (n == 0) { set_status(e, ""); return; }
    snprintf(buf, sizeof buf, "%d unsaved change%s", n, n == 1 ? "" : "s");
    set_status(e, buf);
}

static row_t *row_at(const kt_edit *e, int row) { return (e && row >= 0 && row < e->nrows) ? &e->rows[row] : NULL; }

/* ---------------------------------------------------------------- lifecycle and load */

kt_edit *kt_edit_new(void)
{
    kt_edit *e = (kt_edit *)calloc(1, sizeof *e);
    if (!e) return NULL;
    e->status = kt_strdup("");
    if (!e->status) { free(e); return NULL; }
    return e;
}

void kt_edit_free(kt_edit *e)
{
    int i;
    if (!e) return;
    for (i = 0; i < e->nrows; i++) row_free(&e->rows[i]);
    classes_free(e);
    free(e->rows);
    free(e->status);
    free(e);
}

/* One edited row, remembered across a reload (class NAMES, so a changed class list does not matter). */
/* roles_edited / enabled_edited: only the part the user changed is kept; the other one follows the server. */
typedef struct { char *name; int enabled; int enabled_edited; int roles_edited; char **sel; int nsel; } kept_t;

static void kept_free(kept_t *k, int n)
{
    int i, j;
    for (i = 0; i < n; i++) {
        for (j = 0; j < k[i].nsel; j++) free(k[i].sel[j]);
        free(k[i].sel);
        free(k[i].name);
    }
    free(k);
}

/* Builds the row's stored data from one JSON model; roles0 = the "class" (primary) first, then "roles". */
static int row_from_json(kt_edit *e, row_t *r, const kt_json *m)
{
    const char *name = kt_json_string(kt_json_get(m, "name"), "");
    const char *cls = kt_json_string(kt_json_get(m, "class"), "");
    const kt_json *roles = kt_json_get(m, "roles");
    size_t i, n = kt_json_count(roles);
    char buf[32];

    memset(r, 0, sizeof *r);
    if (!safe_name(name, 1)) return -1;
    r->name = kt_strdup(name);
    r->status = kt_strdup(kt_json_string(kt_json_get(m, "status"), ""));
    kt_fmt_tokens(kt_json_is_number(kt_json_get(m, "context_window")),
                  kt_json_number(kt_json_get(m, "context_window"), 0.0), buf, sizeof buf);
    r->context = kt_strdup(buf);
    kt_fmt_tokens(kt_json_is_number(kt_json_get(m, "max_output")),
                  kt_json_number(kt_json_get(m, "max_output"), 0.0), buf, sizeof buf);
    r->maxout = kt_strdup(buf);
    r->enabled0 = r->enabled = kt_json_bool(kt_json_get(m, "enabled"), 0);
    r->roles0 = (char **)calloc(n + 2, sizeof *r->roles0);
    if (!r->name || !r->status || !r->context || !r->maxout || !r->roles0) { row_free(r); return -1; }
    if (safe_name(cls, 0) && add_class(e, cls) >= 0 && (r->roles0[r->nroles0] = kt_strdup(cls)) != NULL) r->nroles0++;
    for (i = 0; i < n; i++) {
        const char *s = kt_json_string(kt_json_at(roles, i), "");
        if (!safe_name(s, 0) || add_class(e, s) < 0 || stored_has(r, s)) continue;
        if ((r->roles0[r->nroles0] = kt_strdup(s)) != NULL) r->nroles0++;
    }
    return 0;
}

int kt_edit_load(kt_edit *e, const struct cJSON *models, const struct cJSON *classes)
{
    kept_t *kept = NULL;
    int nkept = 0, i, c, k = 0;
    size_t m, nm;
    row_t *nr;

    if (!e || !models || e->busy) return -1;

    /* 1. remember the edited rows by names */
    kept = (kept_t *)calloc((size_t)(e->nrows ? e->nrows : 1), sizeof *kept);
    if (!kept) return -1;
    for (i = 0; i < e->nrows; i++) {
        row_t *r = &e->rows[i];
        if (!dirty_of(e, r)) continue;
        kept[nkept].name = kt_strdup(r->name);
        kept[nkept].enabled = r->enabled;
        kept[nkept].enabled_edited = r->enabled != r->enabled0;
        kept[nkept].roles_edited = roles_dirty(e, r);
        kept[nkept].sel = (char **)calloc((size_t)(sel_count(e, r) + 1), sizeof(char *));
        if (!kept[nkept].name || !kept[nkept].sel) { nkept++; continue; }
        for (c = 0; c < e->nclasses; c++) {
            char *d;
            if (!r->sel[c] || !kept[nkept].roles_edited) continue;
            d = kt_strdup(e->classes[c]);
            if (d) kept[nkept].sel[kept[nkept].nsel++] = d;
        }
        nkept++;
    }

    /* 2. the new class list, then the new rows (a row may add a class the list does not know) */
    for (i = 0; i < e->nrows; i++) row_free(&e->rows[i]);
    free(e->rows);
    e->rows = NULL;
    e->nrows = 0;
    if (classes) {
        classes_free(e);
        nm = kt_json_count(classes);
        for (m = 0; m < nm; m++) add_class(e, kt_json_string(kt_json_get(kt_json_at(classes, m), "name"), ""));
    }
    nm = kt_json_count(models);
    nr = (row_t *)calloc(nm ? nm : 1, sizeof *nr);
    if (!nr) { kept_free(kept, nkept); return -1; }
    for (m = 0; m < nm; m++)
        if (row_from_json(e, &nr[k], kt_json_at(models, m)) == 0) k++;

    /* 3. selections: the stored roles, or the kept edit of the same model */
    for (i = 0; i < k; i++) {
        int j, edited = -1;
        nr[i].sel = (unsigned char *)calloc((size_t)(e->nclasses ? e->nclasses : 1), 1);
        if (!nr[i].sel) continue;
        for (j = 0; j < nkept; j++)
            if (kept[j].name && strcmp(kept[j].name, nr[i].name) == 0) edited = j;
        if (edited >= 0 && kept[edited].nsel > 0) {
            int any = 0;
            for (j = 0; j < kept[edited].nsel; j++) {
                c = class_index(e, kept[edited].sel[j]);
                if (c >= 0) { nr[i].sel[c] = 1; any = 1; }
            }
            if (any) {
                if (kept[edited].enabled_edited) nr[i].enabled = kept[edited].enabled;
                continue;
            }
            memset(nr[i].sel, 0, (size_t)(e->nclasses ? e->nclasses : 1));
        }
        for (j = 0; j < nr[i].nroles0; j++) {
            c = class_index(e, nr[i].roles0[j]);
            if (c >= 0) nr[i].sel[c] = 1;
        }
        if (edited >= 0 && kept[edited].enabled_edited) nr[i].enabled = kept[edited].enabled;
    }
    e->rows = nr;
    e->nrows = k;
    for (i = 0; i < e->nrows; i++) if (e->rows[i].sel) refresh_text(e, &e->rows[i]);
    kept_free(kept, nkept);
    return 0;
}

/* ---------------------------------------------------------------- read side */

int kt_edit_nmodels(const kt_edit *e) { return e ? e->nrows : 0; }
int kt_edit_nclasses(const kt_edit *e) { return e ? e->nclasses : 0; }

const char *kt_edit_class_name(const kt_edit *e, int c)
{
    return (e && c >= 0 && c < e->nclasses) ? e->classes[c] : "";
}

const char *kt_edit_model_name(const kt_edit *e, int row) { const row_t *r = row_at(e, row); return r ? r->name : ""; }
const char *kt_edit_model_status(const kt_edit *e, int row) { const row_t *r = row_at(e, row); return r ? r->status : ""; }
const char *kt_edit_model_context(const kt_edit *e, int row) { const row_t *r = row_at(e, row); return r ? r->context : ""; }
const char *kt_edit_model_maxout(const kt_edit *e, int row) { const row_t *r = row_at(e, row); return r ? r->maxout : ""; }
int         kt_edit_enabled(const kt_edit *e, int row) { const row_t *r = row_at(e, row); return r ? r->enabled : 0; }

int kt_edit_has_role(const kt_edit *e, int row, int c)
{
    const row_t *r = row_at(e, row);
    return (r && r->sel && c >= 0 && c < e->nclasses) ? r->sel[c] != 0 : 0;
}

int kt_edit_is_primary(const kt_edit *e, int row, int c)
{
    const row_t *r = row_at(e, row);
    return r && r->sel && c >= 0 && c < e->nclasses && primary_idx(e, r) == c;
}

const char *kt_edit_roles_text(const kt_edit *e, int row)
{
    const row_t *r = row_at(e, row);
    return (r && r->text) ? r->text : "";
}

int kt_edit_row_dirty(const kt_edit *e, int row)
{
    const row_t *r = row_at(e, row);
    return r && r->sel && dirty_of(e, r);
}

int kt_edit_dirty_count(const kt_edit *e)
{
    int i, n = 0;
    for (i = 0; e && i < e->nrows; i++) n += kt_edit_row_dirty(e, i) ? 1 : 0;
    return n;
}

const char *kt_edit_status(const kt_edit *e) { return e ? e->status : ""; }
int         kt_edit_busy(const kt_edit *e) { return e ? e->busy : 0; }

/* ---------------------------------------------------------------- edits */

void kt_edit_set_status(kt_edit *e, const char *text) { if (e) set_status(e, text); }

void kt_edit_set_enabled(kt_edit *e, int row, int on)
{
    row_t *r = row_at(e, row);
    if (!r || e->busy) return;
    r->enabled = on ? 1 : 0;
    pending_status(e);
}

int kt_edit_set_role(kt_edit *e, int row, int c, int on)
{
    row_t *r = row_at(e, row);
    if (!r || !r->sel || e->busy || c < 0 || c >= e->nclasses) return -1;
    if (!on && r->sel[c] && sel_count(e, r) <= 1) {
        char buf[160];
        snprintf(buf, sizeof buf, "%s keeps at least one role", r->name);
        set_status(e, buf);
        return -1;
    }
    r->sel[c] = on ? 1 : 0;
    refresh_text(e, r);
    pending_status(e);
    return 0;
}

void kt_edit_cancel(kt_edit *e)
{
    int i, c;
    if (!e || e->busy) return;
    for (i = 0; i < e->nrows; i++) {
        row_t *r = &e->rows[i];
        if (!r->sel) continue;
        r->enabled = r->enabled0;
        for (c = 0; c < e->nclasses; c++) r->sel[c] = stored_has(r, e->classes[c]) ? 1 : 0;
        refresh_text(e, r);
    }
    set_status(e, "Changes discarded");
}

/* ---------------------------------------------------------------- save */

/* roles to send: the primary first, the rest in class order.  0 = it fits in buf; -1 = too long (buf = ""). */
static int role_list_json(const kt_edit *e, const row_t *r, char *buf, size_t sz)
{
    kt_sb sb;
    int c, p = primary_idx(e, r), first = 1;
    char *s;
    kt_sb_init(&sb);
    kt_sb_append(&sb, "{\"roles\":[");
    if (p >= 0) { kt_sb_printf(&sb, "\"%s\"", e->classes[p]); first = 0; }
    for (c = 0; c < e->nclasses; c++) {
        if (!r->sel[c] || c == p) continue;
        kt_sb_printf(&sb, "%s\"%s\"", first ? "" : ",", e->classes[c]);
        first = 0;
    }
    kt_sb_printf(&sb, "],\"primary\":\"%s\"}", p >= 0 ? e->classes[p] : "");
    s = kt_sb_take(&sb);
    if (!s || strlen(s) >= sz) { buf[0] = '\0'; free(s); return -1; }
    memcpy(buf, s, strlen(s) + 1);
    free(s);
    return 0;
}

kt_edit_call *kt_edit_plan(kt_edit *e, int *n)
{
    kt_edit_call *calls;
    int i, k = 0, pass;

    *n = 0;
    if (!e || e->busy) return NULL;
    if (kt_edit_dirty_count(e) == 0) { set_status(e, "No changes"); return NULL; }
    calls = (kt_edit_call *)calloc((size_t)e->nrows * 2u, sizeof *calls);
    if (!calls) return NULL;
    for (pass = 0; pass < 2; pass++) {          /* roles first, then enabled */
        for (i = 0; i < e->nrows; i++) {
            row_t *r = &e->rows[i];
            kt_edit_call *cl;
            int fits;
            if (!r->sel) continue;
            if (pass == 0 && !roles_dirty(e, r)) continue;
            if (pass == 1 && r->enabled == r->enabled0) continue;
            cl = &calls[k++];
            cl->is_roles = pass == 0;
            /* never send a truncated name or body: such a call fails up front (err set = the runner skips it) */
            fits = snprintf(cl->model, sizeof cl->model, "%s", r->name) < (int)sizeof cl->model
                   && snprintf(cl->path, sizeof cl->path, "/kiko/v1/models/%s/%s", r->name,
                               pass == 0 ? "roles" : "enabled") < (int)sizeof cl->path;
            if (!fits) {
                snprintf(cl->err, sizeof cl->err, "model name too long");
                cl->path[0] = '\0';
                continue;
            }
            if (pass == 0) {
                if (role_list_json(e, r, cl->body, sizeof cl->body) != 0)
                    snprintf(cl->err, sizeof cl->err, "role list too long");
            } else {
                snprintf(cl->body, sizeof cl->body, "{\"enabled\":%s}", r->enabled ? "true" : "false");
            }
        }
    }
    e->busy = 1;
    set_status(e, "Saving...");
    *n = k;
    return calls;
}

int kt_edit_finish(kt_edit *e, const kt_edit_call *calls, int n)
{
    int i, j, c, changed = 0, nerr = 0;
    kt_sb sb;
    char *s;
    char head[64];

    if (!e) return 0;
    e->busy = 0;
    for (i = 0; i < e->nrows; i++) {
        row_t *r = &e->rows[i];
        int roles_ok = 0, en_ok = 0;
        if (!r->sel) continue;
        for (j = 0; j < n; j++) {
            if (strcmp(calls[j].model, r->name) != 0 || !calls[j].ok) continue;
            if (calls[j].is_roles) roles_ok = 1; else en_ok = 1;
        }
        if (roles_ok) {
            /* the written selection becomes the stored one: primary first, the rest in class order */
            int p = primary_idx(e, r), q = 0;
            for (j = 0; j < r->nroles0; j++) free(r->roles0[j]);
            free(r->roles0);
            r->roles0 = (char **)calloc((size_t)(sel_count(e, r) + 1), sizeof(char *));
            r->nroles0 = 0;
            if (r->roles0) {
                if (p >= 0 && (r->roles0[q] = kt_strdup(e->classes[p])) != NULL) q++;
                for (c = 0; c < e->nclasses; c++)
                    if (r->sel[c] && c != p && (r->roles0[q] = kt_strdup(e->classes[c])) != NULL) q++;
                r->nroles0 = q;
            }
        } else {
            for (c = 0; c < e->nclasses; c++) r->sel[c] = stored_has(r, e->classes[c]) ? 1 : 0;
        }
        if (en_ok) r->enabled0 = r->enabled; else r->enabled = r->enabled0;
        if (roles_ok || en_ok) changed++;
        refresh_text(e, r);
    }
    kt_sb_init(&sb);
    snprintf(head, sizeof head, "%d model%s changed", changed, changed == 1 ? "" : "s");
    kt_sb_append(&sb, head);
    for (j = 0; j < n; j++) {
        if (calls[j].ok) continue;
        kt_sb_printf(&sb, "%s %s %s: %s", nerr == 0 ? ". Failed:" : ";", calls[j].model,
                     calls[j].is_roles ? "roles" : "enabled", calls[j].err[0] ? calls[j].err : "failed");
        nerr++;
    }
    s = kt_sb_take(&sb);
    set_status(e, s ? s : head);
    free(s);
    return changed;
}
