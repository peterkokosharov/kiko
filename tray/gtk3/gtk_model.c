/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 *
 * gtk_model.c - the GTK3 "Add model" / "Edit model" dialog of the Edit models window.  One window, top
 * to bottom: Name, Upstream model id, Backend (a drop-down list of the backends kiko knows), Key NAME
 * with a line that says whether a key is stored under it (plus "Open keyring"; the dialog never asks
 * for the key itself), Context and Max out, the Roles (one tick box per class, the primary marked),
 * Enabled, Ping after save, a message line and Save / Cancel.  The Edit models window is modal while
 * the dialog is open.
 *
 * All rules (checks, the JSON bodies, which calls run) live in the common core (kt_model_form.c,
 * kt_model_ops.c); this file shows the fields, reads them back and reports Save / key checks through
 * kt_events.  UI thread only.
 */
#include "gtk_internal.h"

#include <string.h>

#include "kt_model_form.h"

#define MAX_BACKENDS 64

#define C_GOOD "#15803d"
#define C_BAD  "#b91c1c"
#define C_INFO "#374151"

typedef struct {
    GtkWidget *win, *alias, *up, *backend, *key, *keystate, *ctx, *max, *roles_scroll, *roles_box;
    GtkWidget *enabled, *ping, *msg, *save, *cancel, *cred;
    GtkWidget **roles;
    kt_model_form before;
    kt_mf_backend backends[MAX_BACKENDS];
    int    nb, ncls, is_edit, busy, sync, msg_bad;
    char **cls;
    char   asked[112];
    char   primary[64];
} model_dlg;

static model_dlg        M;
static const kt_events *g_ev;

void gtk_model_set_events(const kt_events *events) { g_ev = events; }

/* ---------------------------------------------------------------- small helpers */

static void set_msg(const char *text, const char *color)
{
    gchar *m;
    if (!M.msg) return;
    M.msg_bad = strcmp(color, C_BAD) == 0;
    m = g_markup_printf_escaped("<span foreground=\"%s\">%s</span>", color, text ? text : "");
    gtk_label_set_markup(GTK_LABEL(M.msg), m);
    g_free(m);
}

static void set_keystate(const char *text, const char *color)
{
    gchar *m;
    if (!M.keystate) return;
    m = g_markup_printf_escaped("<span foreground=\"%s\">%s</span>", color, text ? text : "");
    gtk_label_set_markup(GTK_LABEL(M.keystate), m);
    g_free(m);
}

static const kt_mf_backend *chosen_backend(void)
{
    int i = M.backend ? gtk_combo_box_get_active(GTK_COMBO_BOX(M.backend)) : -1;
    return (i >= 0 && i < M.nb) ? &M.backends[i] : NULL;
}

static void read_text(GtkWidget *w, char *dst, size_t sz)
{
    const char *s = gtk_entry_get_text(GTK_ENTRY(w));
    g_strlcpy(dst, s ? s : "", sz);
}

/* ---------------------------------------------------------------- the key line */

static void key_refresh(void)
{
    kt_model_form f;
    const kt_mf_backend *b = chosen_backend();
    char ref[112], line[400];

    if (!M.win) return;
    memset(&f, 0, sizeof f);
    read_text(M.key, f.key_name, sizeof f.key_name);
    if (b) g_strlcpy(f.profile, b->profile, sizeof f.profile);

    if (!f.key_name[0]) {
        M.asked[0] = '\0';
        if (!b) { set_keystate("Choose a backend first.", C_INFO); return; }
        if (!b->key_name[0]) { set_keystate("Empty: the backend needs no key.", C_INFO); return; }
        g_snprintf(line, sizeof line, "Empty: the backend's own key %s is used (%s).", b->key_name,
                   b->key_present ? "found" : "not found - add it in the keyring");
        set_keystate(line, b->key_present ? C_GOOD : C_BAD);
        return;
    }
    if (kt_mf_check_key_name(f.key_name, line, sizeof line) != 0) {
        M.asked[0] = '\0';
        set_keystate(line, C_BAD);
        return;
    }
    kt_mf_key_ref(&f, ref, sizeof ref);
    if (strcmp(ref, M.asked) == 0) return;   /* already asked; the answer shows (or will) */
    g_strlcpy(M.asked, ref, sizeof M.asked);
    set_keystate("checking...", C_INFO);
    if (g_ev && g_ev->on_model_key_check) g_ev->on_model_key_check(g_ev->ctx, ref);
}

static void key_answer(const kt_model_result *r)
{
    char line[480];

    if (!r || !r->key_ref || strcmp(r->key_ref, M.asked) != 0) return;   /* an older question */
    if (!r->ok) {
        g_snprintf(line, sizeof line, "Could not check the key: %s", r->message ? r->message : "?");
        set_keystate(line, C_INFO);
    } else if (r->key_present) {
        set_keystate("Key found in the system keyring.", C_GOOD);
    } else {
        g_snprintf(line, sizeof line, "No key stored under this NAME yet. Add it in the keyring (seahorse) "
                                      "or set it in the environment with this NAME.");
        set_keystate(line, C_BAD);
    }
}

/* ---------------------------------------------------------------- fill and read back */

static void fill_backends(const char *current)
{
    int i, sel = -1;

    M.sync++;
    gtk_combo_box_text_remove_all(GTK_COMBO_BOX_TEXT(M.backend));
    for (i = 0; i < M.nb; i++) {
        char label[120];
        if (M.backends[i].profile[0])
            g_snprintf(label, sizeof label, "%s   (%s)", M.backends[i].name, M.backends[i].profile);
        else
            g_snprintf(label, sizeof label, "%s", M.backends[i].name);
        gtk_combo_box_text_append_text(GTK_COMBO_BOX_TEXT(M.backend), label);
        if (current && strcmp(current, M.backends[i].name) == 0) sel = i;
    }
    gtk_combo_box_set_active(GTK_COMBO_BOX(M.backend), sel);
    M.sync--;
}

static void update_role_labels(void)
{
    char prim[64];
    int c;

    /* primary = the stored primary while still ticked, else the first ticked (kt_mf_set_roles rule) */
    prim[0] = '\0';
    if (M.primary[0]) {
        for (c = 0; c < M.ncls; c++)
            if (strcmp(M.cls[c], M.primary) == 0 && gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(M.roles[c]))) {
                g_strlcpy(prim, M.primary, sizeof prim);
                break;
            }
    }
    if (!prim[0]) {
        for (c = 0; c < M.ncls; c++)
            if (gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(M.roles[c]))) {
                g_strlcpy(prim, M.cls[c], sizeof prim);
                break;
            }
    }
    for (c = 0; c < M.ncls; c++) {
        gchar *label = (prim[0] && strcmp(M.cls[c], prim) == 0)
                           ? g_strdup_printf("%s   (primary)", M.cls[c])
                           : g_strdup(M.cls[c]);
        gtk_button_set_label(GTK_BUTTON(M.roles[c]), label);
        g_free(label);
    }
}

static void fill(const kt_model_form *f)
{
    int c;

    M.sync++;
    gtk_entry_set_text(GTK_ENTRY(M.alias), f->alias);
    gtk_entry_set_text(GTK_ENTRY(M.up), f->upstream);
    fill_backends(f->backend);
    gtk_entry_set_text(GTK_ENTRY(M.key), f->key_name);
    gtk_entry_set_text(GTK_ENTRY(M.ctx), f->context);
    gtk_entry_set_text(GTK_ENTRY(M.max), f->maxout);
    for (c = 0; c < M.ncls; c++)
        gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(M.roles[c]), kt_mf_has_role(f, M.cls[c]) ? TRUE : FALSE);
    update_role_labels();
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(M.enabled), f->enabled ? TRUE : FALSE);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(M.ping), f->ping ? TRUE : FALSE);
    M.sync--;
}

static void read_form(kt_model_form *f)
{
    const kt_mf_backend *b = chosen_backend();
    unsigned char *ticks;
    int c;

    *f = M.before;
    read_text(M.alias, f->alias, sizeof f->alias);
    read_text(M.up, f->upstream, sizeof f->upstream);
    read_text(M.key, f->key_name, sizeof f->key_name);
    read_text(M.ctx, f->context, sizeof f->context);
    read_text(M.max, f->maxout, sizeof f->maxout);
    if (b) {
        g_strlcpy(f->backend, b->name, sizeof f->backend);
        g_strlcpy(f->profile, b->profile, sizeof f->profile);
    } else if (M.nb > 0 || !M.is_edit) {
        f->backend[0] = '\0';          /* nothing chosen */
    }
    ticks = g_new0(unsigned char, M.ncls ? M.ncls : 1);
    for (c = 0; c < M.ncls; c++)
        ticks[c] = (unsigned char)(gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(M.roles[c])) ? 1 : 0);
    if (M.ncls > 0) kt_mf_set_roles(f, (const char *const *)M.cls, ticks, M.ncls);
    g_free(ticks);
    f->enabled = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(M.enabled)) ? 1 : 0;
    f->ping = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(M.ping)) ? 1 : 0;
}

/* ---------------------------------------------------------------- signals */

static void on_role_toggled(GtkToggleButton *b, gpointer data)
{
    (void)b; (void)data;
    if (M.sync) return;
    update_role_labels();
}

static void on_backend_changed(GtkComboBox *b, gpointer data)
{
    (void)b; (void)data;
    if (M.sync || !M.win) return;
    M.asked[0] = '\0';
    key_refresh();
}

static void on_key_focus_out(GtkWidget *w, GdkEventFocus *ev, gpointer data)
{
    (void)w; (void)ev; (void)data;
    if (M.sync) return;
    key_refresh();
}

static void on_changed(GtkEditable *e, gpointer data)
{
    (void)e; (void)data;
    if (!M.busy && M.msg_bad) set_msg("", C_INFO);   /* the user fixes it */
}

static void on_cred(GtkButton *b, gpointer data)
{
    GError *err = NULL;
    char *argv[2];
    (void)b; (void)data;
    argv[0] = (char *)"seahorse";   /* Passwords and Keys */
    argv[1] = NULL;
    if (!g_spawn_async(NULL, argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, &err))
        g_clear_error(&err);
}

static GtkWidget *field_of(int which)
{
    switch (which) {
    case KT_MF_F_ALIAS: return M.alias;
    case KT_MF_F_UPSTREAM: return M.up;
    case KT_MF_F_BACKEND: return M.backend;
    case KT_MF_F_KEY: return M.key;
    case KT_MF_F_CONTEXT: return M.ctx;
    case KT_MF_F_MAXOUT: return M.max;
    default: return M.ncls > 0 ? M.roles[0] : M.alias;
    }
}

static void model_close(void)
{
    if (M.win) gtk_widget_destroy(M.win);
}

static void on_save(GtkButton *b, gpointer data)
{
    kt_model_form now;
    char err[300];
    int bad;
    (void)b; (void)data;
    if (M.busy || !M.win) return;
    read_form(&now);
    bad = kt_mf_validate(&now, NULL, err, sizeof err);   /* the presenter checks again, with the model list */
    if (bad != KT_MF_OK) {
        set_msg(err, C_BAD);
        gtk_widget_grab_focus(field_of(bad));
        return;
    }
    M.busy = 1;
    gtk_widget_set_sensitive(M.save, FALSE);
    set_msg(now.enabled ? "Saving... (switching on sends a test question first: up to 40 s)" : "Saving...", C_INFO);
    if (g_ev && g_ev->on_model_save) g_ev->on_model_save(g_ev->ctx, &now, M.is_edit ? &M.before : NULL);
}

static void on_cancel(GtkButton *b, gpointer data)
{
    (void)b; (void)data;
    model_close();
}

static gboolean on_key_press(GtkWidget *w, GdkEventKey *ev, gpointer data)
{
    (void)w; (void)data;
    if (ev->keyval == GDK_KEY_Escape) {
        model_close();
        return TRUE;
    }
    return FALSE;
}

static void on_destroy(GtkWidget *w, gpointer data)
{
    int c;
    (void)w; (void)data;
    for (c = 0; c < M.ncls; c++) g_free(M.cls ? M.cls[c] : NULL);
    g_free(M.cls);
    g_free(M.roles);
    memset(&M, 0, sizeof M);   /* a late gtk_model_done finds no window and is dropped */
}

/* ---------------------------------------------------------------- window */

static GtkWidget *add_label(GtkGrid *g, const char *text, int row, int col, int span)
{
    GtkWidget *l = gtk_label_new(text);
    gtk_widget_set_halign(l, GTK_ALIGN_START);
    gtk_label_set_xalign(GTK_LABEL(l), 0.0f);
    gtk_grid_attach(g, l, col, row, span, 1);
    return l;
}

static GtkWidget *make_entry(int width, int limit)
{
    GtkWidget *e = gtk_entry_new();
    gtk_entry_set_width_chars(GTK_ENTRY(e), width);
    gtk_entry_set_max_length(GTK_ENTRY(e), limit);
    g_signal_connect(e, "changed", G_CALLBACK(on_changed), NULL);
    return e;
}

static int create_window(void)
{
    GtkWidget *box, *grid, *keybox, *ctxbox, *roles_frame, *buttons, *hint;
    int c;

    M.win = gtk_window_new(GTK_WINDOW_TOPLEVEL);
    gtk_window_set_title(GTK_WINDOW(M.win), M.is_edit ? "kiko - Edit model" : "kiko - Add model");
    gtk_window_set_default_size(GTK_WINDOW(M.win), 640, 600);
    gtk_window_set_modal(GTK_WINDOW(M.win), TRUE);
    if (gtk_edit_window()) gtk_window_set_transient_for(GTK_WINDOW(M.win), GTK_WINDOW(gtk_edit_window()));
    g_signal_connect(M.win, "destroy", G_CALLBACK(on_destroy), NULL);
    g_signal_connect(M.win, "key-press-event", G_CALLBACK(on_key_press), NULL);

    box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    gtk_container_set_border_width(GTK_CONTAINER(box), 12);
    grid = gtk_grid_new();
    gtk_grid_set_column_spacing(GTK_GRID(grid), 10);
    gtk_grid_set_row_spacing(GTK_GRID(grid), 8);
    gtk_box_pack_start(GTK_BOX(box), grid, TRUE, TRUE, 0);

    add_label(GTK_GRID(grid), "Name:", 0, 0, 1);
    M.alias = make_entry(32, 64);
    gtk_widget_set_hexpand(M.alias, TRUE);
    gtk_grid_attach(GTK_GRID(grid), M.alias, 1, 0, 1, 1);
    add_label(GTK_GRID(grid), "Upstream model id:", 1, 0, 1);
    M.up = make_entry(32, 200);
    gtk_widget_set_hexpand(M.up, TRUE);
    gtk_grid_attach(GTK_GRID(grid), M.up, 1, 1, 1, 1);

    add_label(GTK_GRID(grid), "Backend:", 2, 0, 1);
    M.backend = gtk_combo_box_text_new();
    gtk_widget_set_hexpand(M.backend, TRUE);
    g_signal_connect(M.backend, "changed", G_CALLBACK(on_backend_changed), NULL);
    gtk_grid_attach(GTK_GRID(grid), M.backend, 1, 2, 1, 1);

    add_label(GTK_GRID(grid), "Key NAME:", 3, 0, 1);
    keybox = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    M.key = make_entry(22, 64);
    gtk_widget_set_hexpand(M.key, TRUE);
    gtk_box_pack_start(GTK_BOX(keybox), M.key, TRUE, TRUE, 0);
    M.cred = gtk_button_new_with_label("Open keyring");
    g_signal_connect(M.cred, "clicked", G_CALLBACK(on_cred), NULL);
    gtk_box_pack_start(GTK_BOX(keybox), M.cred, FALSE, FALSE, 0);
    gtk_grid_attach(GTK_GRID(grid), keybox, 1, 3, 1, 1);
    g_signal_connect(M.key, "focus-out-event", G_CALLBACK(on_key_focus_out), NULL);

    M.keystate = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(M.keystate), 0.0f);
    gtk_label_set_line_wrap(GTK_LABEL(M.keystate), TRUE);
    gtk_grid_attach(GTK_GRID(grid), M.keystate, 1, 4, 1, 1);
    hint = gtk_label_new("Only the NAME of the key, never the key itself. Empty = the backend's own key.");
    gtk_label_set_xalign(GTK_LABEL(hint), 0.0f);
    gtk_label_set_line_wrap(GTK_LABEL(hint), TRUE);
    gtk_grid_attach(GTK_GRID(grid), hint, 1, 5, 1, 1);

    ctxbox = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_pack_start(GTK_BOX(ctxbox), gtk_label_new("Context (tokens):"), FALSE, FALSE, 0);
    M.ctx = make_entry(10, 20);
    gtk_box_pack_start(GTK_BOX(ctxbox), M.ctx, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(ctxbox), gtk_label_new("Max out:"), FALSE, FALSE, 0);
    M.max = make_entry(10, 20);
    gtk_box_pack_start(GTK_BOX(ctxbox), M.max, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(ctxbox), gtk_label_new(""), TRUE, TRUE, 0);
    gtk_grid_attach(GTK_GRID(grid), ctxbox, 1, 6, 1, 1);
    hint = gtk_label_new("For example 128000 or 128k. Empty = not known.");
    gtk_label_set_xalign(GTK_LABEL(hint), 0.0f);
    gtk_grid_attach(GTK_GRID(grid), hint, 1, 7, 1, 1);

    add_label(GTK_GRID(grid), "Roles:", 8, 0, 1);
    roles_frame = gtk_frame_new(NULL);
    M.roles_scroll = gtk_scrolled_window_new(NULL, NULL);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(M.roles_scroll), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_widget_set_size_request(M.roles_scroll, -1, 130);
    M.roles_box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 2);
    gtk_container_set_border_width(GTK_CONTAINER(M.roles_box), 6);
    M.roles = g_new0(GtkWidget *, M.ncls ? M.ncls : 1);
    for (c = 0; c < M.ncls; c++) {
        M.roles[c] = gtk_check_button_new_with_label(M.cls[c]);
        g_signal_connect(M.roles[c], "toggled", G_CALLBACK(on_role_toggled), NULL);
        gtk_box_pack_start(GTK_BOX(M.roles_box), M.roles[c], FALSE, FALSE, 0);
    }
    gtk_container_add(GTK_CONTAINER(M.roles_scroll), M.roles_box);
    gtk_container_add(GTK_CONTAINER(roles_frame), M.roles_scroll);
    gtk_grid_attach(GTK_GRID(grid), roles_frame, 1, 8, 1, 1);

    M.enabled = gtk_check_button_new_with_label("Enabled (kiko first sends a test question; no answer = it stays off)");
    gtk_grid_attach(GTK_GRID(grid), M.enabled, 1, 9, 1, 1);
    M.ping = gtk_check_button_new_with_label("Ping after save");
    gtk_grid_attach(GTK_GRID(grid), M.ping, 1, 10, 1, 1);

    M.msg = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(M.msg), 0.0f);
    gtk_label_set_line_wrap(GTK_LABEL(M.msg), TRUE);
    gtk_widget_set_hexpand(M.msg, TRUE);
    gtk_box_pack_start(GTK_BOX(box), M.msg, FALSE, FALSE, 0);

    buttons = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    M.cancel = gtk_button_new_with_label("Cancel");
    M.save = gtk_button_new_with_label("Save");
    gtk_widget_set_can_default(M.save, TRUE);
    g_signal_connect(M.cancel, "clicked", G_CALLBACK(on_cancel), NULL);
    g_signal_connect(M.save, "clicked", G_CALLBACK(on_save), NULL);
    gtk_box_pack_end(GTK_BOX(buttons), M.save, FALSE, FALSE, 0);
    gtk_box_pack_end(GTK_BOX(buttons), M.cancel, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(box), buttons, FALSE, FALSE, 0);

    gtk_container_add(GTK_CONTAINER(M.win), box);
    return 0;
}

/* ---------------------------------------------------------------- public API */

int gtk_model_open(const kt_model_form *form, const kt_mf_backend *backends, int nbackends,
                   const char *const *classes, int nclasses)
{
    int c;

    if (!form) return -1;
    if (M.win) { gtk_window_present(GTK_WINDOW(M.win)); return 0; }

    memset(&M, 0, sizeof M);
    M.is_edit = form->orig[0] != '\0';
    M.before = *form;
    M.nb = nbackends > MAX_BACKENDS ? MAX_BACKENDS : nbackends;
    if (M.nb > 0 && backends) memcpy(M.backends, backends, (size_t)M.nb * sizeof M.backends[0]);
    if (M.nb == 0 && form->backend[0]) {          /* an older kiko lists no backends: keep the model's own */
        g_strlcpy(M.backends[0].name, form->backend, sizeof M.backends[0].name);
        g_strlcpy(M.backends[0].profile, form->profile, sizeof M.backends[0].profile);
        M.nb = 1;
    }
    M.ncls = nclasses > 0 ? nclasses : 0;
    M.cls = g_new0(char *, M.ncls ? M.ncls : 1);
    for (c = 0; c < M.ncls; c++) M.cls[c] = g_strdup(classes && classes[c] ? classes[c] : "");
    kt_mf_primary(form, M.primary, sizeof M.primary);

    if (create_window() != 0) return -1;
    fill(form);
    if (M.nb == 0) set_msg("kiko listed no backends (an older kiko?): the model cannot be saved here.", C_BAD);
    gtk_widget_show_all(M.win);
    gtk_window_present(GTK_WINDOW(M.win));
    gtk_widget_grab_focus(M.alias);
    key_refresh();
    return 0;
}

void gtk_model_done(const kt_model_result *r)
{
    if (!M.win || !r) return;
    if (r->kind == KT_MR_KEY) { key_answer(r); return; }
    if (r->kind != KT_MR_SAVE || !M.busy) return;
    M.busy = 0;
    if (M.save) gtk_widget_set_sensitive(M.save, TRUE);
    if (r->ok) { model_close(); return; }             /* the Edit models status line shows the outcome */
    set_msg(r->message ? r->message : "Not saved.", C_BAD);
}

void gtk_model_close(void)
{
    model_close();
}
