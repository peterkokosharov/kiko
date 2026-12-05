/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 *
 * gtk_edit.c - the GTK3 "Edit models" window: a GtkGrid with one row per model - an Enabled GtkCheckButton, the
 * name (a flat button: clicking it selects the row for Edit/Delete), a Roles GtkMenuButton (shows the selected roles
 * as text, primary first) whose GtkPopover lists ALL classes, each with a GtkCheckButton, a Key reference GtkEntry
 * with a green / red / grey dot, Status, Last check, Context, Max out and a Ping button.
 *
 * Above the table: a Search box (filters by name, upstream id, backend or roles) and the status line.  Below it:
 * Save changes / Cancel / Refresh / Ping all on the left and Add model... / Edit... / Delete... on the right.
 *
 * Every rule (at least one role, primary, dirty state, the save plan, key reference checks) lives in the common core
 * (kt_edit.c); this file only renders the kt_edit getters and reports the user's actions through kt_events.
 * The kt_edit pointer is valid only during gtk_edit_show, so everything the buttons need later is snapshotted.
 * UI thread only.
 */
#include "gtk_internal.h"

#include <string.h>

#include "kt_edit.h"
#include "kt_model_form.h"

#define MAX_BACKENDS 64

#define C_GOOD "#15803d"
#define C_BAD  "#b91c1c"
#define C_NONE "#9ca3af"
#define C_INFO "#374151"

typedef struct {
    GtkWidget *enabled, *name, *roles_btn, *roles_label, *keydot, *keybox, *key;
    GtkWidget *status, *last, *context, *maxout, *ping;
    GtkWidget *popover;
    GtkWidget **checks;      /* one per class */
} grow;

typedef struct {
    char *name;
    char *key_ref;
    char *key_text;
    char *status;
    char *reason;
    int   key_state;
    int   dirty;
} row_info;

static struct {
    GtkWidget *win, *status, *infoline, *scroll, *grid;
    GtkWidget *save, *cancel, *refresh, *pingall, *add, *editm, *del;
    GtkWidget *search, *count;
    grow      *rows;
    int        nrows, rows_cap, ncls;
    gchar     *sig;          /* model names + class names of the last build: a change rebuilds the grid */
    int        sync;         /* > 0 while we set widgets ourselves: no events */
    int        busy;
    int        closing;
    int        sel;          /* the selected model row (for Edit/Delete), -1 = none */
    char       filter[96];   /* the Search box */
    row_info  *info;
    gboolean  *shown;        /* the row matches the Search box */
    kt_model_form *forms;    /* what Edit model opens, and the Search filter reads */
    char     **cls;          /* UTF-8 class names (the model dialog's roles) */
    kt_mf_backend backends[MAX_BACKENDS];
    int        nb;
} E;

static const kt_events *g_ev;

void gtk_edit_set_events(const kt_events *events) { g_ev = events; }

GtkWidget *gtk_edit_window(void) { return E.win; }

/* ---------------------------------------------------------------- snapshot */

static void info_free(void)
{
    int r;
    for (r = 0; r < E.nrows; r++) {
        g_free(E.info[r].name);
        g_free(E.info[r].key_ref);
        g_free(E.info[r].key_text);
        g_free(E.info[r].status);
        g_free(E.info[r].reason);
    }
    g_free(E.info);
    g_free(E.forms);
    g_free(E.shown);
    E.info = NULL;
    E.forms = NULL;
    E.shown = NULL;
}

static void classes_free(void)
{
    int c;
    for (c = 0; c < E.ncls; c++) g_free(E.cls[c]);
    g_free(E.cls);
    E.cls = NULL;
    E.ncls = 0;
}

/* Take a copy of everything the widgets need after gtk_edit_show returns. */
static void snapshot(const kt_edit *e)
{
    char buf[400];
    int r, c;

    info_free();
    E.nrows = kt_edit_nmodels(e);
    E.ncls = kt_edit_nclasses(e);
    E.info = g_new0(row_info, E.nrows ? E.nrows : 1);
    E.forms = g_new0(kt_model_form, E.nrows ? E.nrows : 1);
    E.shown = g_new0(gboolean, E.nrows ? E.nrows : 1);
    E.cls = g_new0(char *, E.ncls ? E.ncls : 1);
    for (c = 0; c < E.ncls; c++) E.cls[c] = g_strdup(kt_edit_class_name(e, c));

    for (r = 0; r < E.nrows; r++) {
        row_info *s = &E.info[r];
        s->name = g_strdup(kt_edit_model_name(e, r));
        s->key_ref = g_strdup(kt_edit_key_ref(e, r));
        s->key_text = g_strdup(kt_edit_key_text(e, r));
        s->status = g_strdup(kt_edit_model_status(e, r));
        kt_edit_status_reason(e, r, buf, sizeof buf);
        s->reason = g_strdup(buf);
        s->key_state = kt_edit_key_state(e, r);
        s->dirty = kt_edit_row_dirty(e, r);
        if (kt_mf_from_edit(e, r, &E.forms[r]) != 0) kt_mf_new(&E.forms[r]);
    }
    E.nb = kt_mf_backends(e, E.backends, MAX_BACKENDS);
}

/* ---------------------------------------------------------------- signals */

static int any_dirty(void)
{
    int r;
    for (r = 0; r < E.nrows; r++) if (E.info[r].dirty) return 1;
    return 0;
}

static void update_info(void);

static void on_enabled_toggled(GtkToggleButton *b, gpointer data)
{
    if (E.sync || !g_ev || !g_ev->on_edit_enabled) return;
    g_ev->on_edit_enabled(g_ev->ctx, GPOINTER_TO_INT(data), gtk_toggle_button_get_active(b) ? 1 : 0);
}

static void on_role_toggled(GtkToggleButton *b, gpointer data)
{
    int code = GPOINTER_TO_INT(data);
    if (E.sync || !g_ev || !g_ev->on_edit_role) return;
    g_ev->on_edit_role(g_ev->ctx, code >> 16, code & 0xffff, gtk_toggle_button_get_active(b) ? 1 : 0);
}

static gboolean on_popover_key(GtkWidget *w, GdkEventKey *ev, gpointer data)
{
    (void)data;
    if (ev->keyval == GDK_KEY_Return || ev->keyval == GDK_KEY_KP_Enter || ev->keyval == GDK_KEY_ISO_Enter) {
        gtk_popover_popdown(GTK_POPOVER(w));   /* Esc and a click outside close a modal popover by themselves */
        return TRUE;
    }
    return FALSE;
}

static void commit_key(int r)
{
    const char *txt;
    char *old;
    if (E.sync || E.closing || r < 0 || r >= E.nrows || !g_ev || !g_ev->on_edit_key_ref) return;
    txt = gtk_entry_get_text(GTK_ENTRY(E.rows[r].key));
    if (!txt) txt = "";
    if (strcmp(txt, E.info[r].key_ref ? E.info[r].key_ref : "") == 0) return;
    old = E.info[r].key_ref;
    E.info[r].key_ref = g_strdup(txt);   /* stop a second commit while the reload runs */
    g_free(old);
    g_ev->on_edit_key_ref(g_ev->ctx, r, txt);
}

static gboolean on_key_activate(GtkWidget *w, gpointer data)
{
    (void)w;
    commit_key(GPOINTER_TO_INT(data));
    return TRUE;
}

static gboolean on_key_focus_out(GtkWidget *w, GdkEventFocus *ev, gpointer data)
{
    (void)w; (void)ev;
    commit_key(GPOINTER_TO_INT(data));
    return FALSE;
}

static void on_ping(GtkButton *b, gpointer data)
{
    (void)b;
    if (E.busy || !g_ev || !g_ev->on_edit_ping) return;
    g_ev->on_edit_ping(g_ev->ctx, GPOINTER_TO_INT(data));
}

static void on_save(GtkButton *b, gpointer data)
{
    (void)b; (void)data;
    if (g_ev && g_ev->on_edit_save) g_ev->on_edit_save(g_ev->ctx);
}

static void on_cancel(GtkButton *b, gpointer data)
{
    (void)b; (void)data;
    if (g_ev && g_ev->on_edit_cancel) g_ev->on_edit_cancel(g_ev->ctx);
}

static void on_refresh(GtkButton *b, gpointer data)
{
    (void)b; (void)data;
    if (g_ev && g_ev->on_dialog_button) g_ev->on_dialog_button(g_ev->ctx, "models", "refresh");
}

static void on_ping_all(GtkButton *b, gpointer data)
{
    (void)b; (void)data;
    if (E.busy || !g_ev || !g_ev->on_edit_ping) return;
    g_ev->on_edit_ping(g_ev->ctx, -1);
}

static void on_select(GtkButton *b, gpointer data)
{
    int r = GPOINTER_TO_INT(data), i;
    (void)b;
    E.sel = r;
    for (i = 0; i < E.nrows; i++) {
        if (!E.rows[i].name) continue;
        {
            gchar *txt = g_strdup_printf("%s%s%s", (i == E.sel) ? "\342\226\266 " : "",   /* a black right triangle */
                                         E.info[i].name ? E.info[i].name : "",
                                         E.info[i].dirty ? " *" : "");
            gtk_button_set_label(GTK_BUTTON(E.rows[i].name), txt);
            g_free(txt);
        }
    }
    update_info();
}

static int can_change_models(void)
{
    if (E.busy) return -1;
    if (!g_ev || !g_ev->on_model_save) {
        gtk_label_set_text(GTK_LABEL(E.infoline), "This tray cannot add, edit or delete models.");
        return -1;
    }
    if (any_dirty()) {
        gtk_label_set_text(GTK_LABEL(E.infoline), "First save or cancel the changes in the table (Save changes / Cancel).");
        return -1;
    }
    return 0;
}

static void on_add(GtkButton *b, gpointer data)
{
    kt_model_form f;
    (void)b; (void)data;
    if (can_change_models() != 0) return;
    kt_mf_new(&f);
    if (E.nb == 1) g_strlcpy(f.backend, E.backends[0].name, sizeof f.backend);
    gtk_model_open(&f, E.backends, E.nb, (const char *const *)E.cls, E.cls ? E.ncls : 0);
}

static void on_edit_model(GtkButton *b, gpointer data)
{
    (void)b; (void)data;
    if (E.sel < 0 || E.sel >= E.nrows || !E.shown[E.sel]) {
        gtk_label_set_text(GTK_LABEL(E.infoline), "Select a model first (click its name), then Edit...");
        return;
    }
    if (can_change_models() != 0) return;
    gtk_model_open(&E.forms[E.sel], E.backends, E.nb, (const char *const *)E.cls, E.cls ? E.ncls : 0);
}

static void ask_delete(const char *name, int last_role)
{
    GtkWidget *dlg;
    char *copy;
    int resp;
    if (!name || !name[0]) return;
    copy = g_strdup(name);   /* the poll may replace the snapshot while the dialog runs */
    dlg = gtk_message_dialog_new(GTK_WINDOW(E.win), GTK_DIALOG_MODAL | GTK_DIALOG_DESTROY_WITH_PARENT,
                                 GTK_MESSAGE_QUESTION, GTK_BUTTONS_YES_NO,
                                 last_role ? "Delete the model \"%s\" anyway?" : "Delete the model \"%s\"?", copy);
    gtk_window_set_title(GTK_WINDOW(dlg), "kiko - Delete model");
    gtk_message_dialog_format_secondary_text(GTK_MESSAGE_DIALOG(dlg),
        last_role ? "It is the last enabled model of a role. Deleting it leaves that role without a model."
                  : "This cannot be undone. If you may need it again, untick Enabled instead.");
    resp = gtk_dialog_run(GTK_DIALOG(dlg));
    gtk_widget_destroy(dlg);
    if (resp == GTK_RESPONSE_YES && g_ev && g_ev->on_model_delete)
        g_ev->on_model_delete(g_ev->ctx, copy, last_role ? 1 : 0);
    g_free(copy);
}

static void on_delete(GtkButton *b, gpointer data)
{
    (void)b; (void)data;
    if (E.sel < 0 || E.sel >= E.nrows || !E.shown[E.sel]) {
        gtk_label_set_text(GTK_LABEL(E.infoline), "Select a model first (click its name), then Delete...");
        return;
    }
    if (can_change_models() != 0) return;
    ask_delete(E.info[E.sel].name, 0);
}

void gtk_edit_model_done(const kt_model_result *r)
{
    if (!r || r->kind != KT_MR_DELETE) return;
    if (r->ok) return;   /* the presenter reloads the table */
    if (r->code && strcmp(r->code, "last_of_role") == 0) ask_delete(r->name, 1);
    else if (r->message && E.info) gtk_label_set_text(GTK_LABEL(E.infoline), r->message);
}

/* ---------------------------------------------------------------- filter / info */

static void apply_filter(void)
{
    int r, nvis = 0;
    gchar *count;
    for (r = 0; r < E.nrows; r++) {
        grow *g = &E.rows[r];
        int on = E.filter[0] ? kt_mf_matches(&E.forms[r], E.filter) : 1;
        E.shown[r] = on ? TRUE : FALSE;
        if (on) nvis++;
        if (!E.rows[r].enabled) continue;
        gtk_widget_set_visible(g->enabled, on);
        gtk_widget_set_visible(g->name, on);
        gtk_widget_set_visible(g->roles_btn, on);
        gtk_widget_set_visible(g->keybox, on);
        gtk_widget_set_visible(g->status, on);
        gtk_widget_set_visible(g->last, on);
        gtk_widget_set_visible(g->context, on);
        gtk_widget_set_visible(g->maxout, on);
        gtk_widget_set_visible(g->ping, on);
    }
    if (E.filter[0]) count = g_strdup_printf("%d of %d shown", nvis, E.nrows);
    else count = g_strdup_printf("%d models", E.nrows);
    gtk_label_set_text(GTK_LABEL(E.count), count);
    g_free(count);
}

static void update_info(void)
{
    if (!E.info) return;
    if (E.sel >= 0 && E.sel < E.nrows && E.shown && E.shown[E.sel]) {
        row_info *r = &E.info[E.sel];
        const char *kw = r->key_state == KT_KEY_PRESENT ? " (key present)"
                       : r->key_state == KT_KEY_MISSING ? " (no key found under it)" : "";
        char buf[800];
        g_snprintf(buf, sizeof buf, "%s: status %s - %s.   Key: %s%s",
                   r->name ? r->name : "", (r->status && r->status[0]) ? r->status : "?",
                   r->reason ? r->reason : "", r->key_text ? r->key_text : "", kw);
        gtk_label_set_text(GTK_LABEL(E.infoline), buf);
    } else {
        gtk_label_set_text(GTK_LABEL(E.infoline),
            "Click a Role or Key cell to edit it.  Select a model and use Edit... to change the whole model.  "
            "Ping checks a model.");
    }
}

static void on_search_changed(GtkEditable *e, gpointer data)
{
    const char *t = gtk_entry_get_text(GTK_ENTRY(e));
    (void)data;
    g_strlcpy(E.filter, t ? t : "", sizeof E.filter);
    apply_filter();
    update_info();
}

/* ---------------------------------------------------------------- grid */

static gchar *signature(const kt_edit *e)
{
    GString *s = g_string_new("");
    int i;
    for (i = 0; i < kt_edit_nmodels(e); i++) g_string_append_printf(s, "%s\n", kt_edit_model_name(e, i));
    g_string_append(s, "--\n");
    for (i = 0; i < kt_edit_nclasses(e); i++) g_string_append_printf(s, "%s\n", kt_edit_class_name(e, i));
    return g_string_free(s, FALSE);
}

static GtkWidget *header_label(const char *text)
{
    GtkWidget *l = gtk_label_new(NULL);
    gchar *m = g_markup_printf_escaped("<b>%s</b>", text);
    gtk_label_set_markup(GTK_LABEL(l), m);
    g_free(m);
    gtk_widget_set_halign(l, GTK_ALIGN_START);
    return l;
}

static GtkWidget *cell_label(void)
{
    GtkWidget *l = gtk_label_new("");
    gtk_widget_set_halign(l, GTK_ALIGN_START);
    gtk_label_set_ellipsize(GTK_LABEL(l), PANGO_ELLIPSIZE_END);
    return l;
}

static void clear_grid(void)
{
    int r;
    GList *kids = gtk_container_get_children(GTK_CONTAINER(E.grid));
    GList *k;
    for (k = kids; k; k = k->next) gtk_widget_destroy(GTK_WIDGET(k->data));
    g_list_free(kids);
    for (r = 0; r < E.rows_cap; r++) g_free(E.rows[r].checks);
    g_free(E.rows);
    E.rows = NULL;
    E.rows_cap = 0;
}

static void build_grid(const kt_edit *e)
{
    static const char *const heads[] = { "Enabled", "Name", "Roles", "Key", "Status", "Last check", "Context",
                                         "Max out", "Ping" };
    int r, c;

    clear_grid();
    E.rows = g_new0(grow, E.nrows ? E.nrows : 1);
    E.rows_cap = E.nrows ? E.nrows : 1;
    for (c = 0; c < 9; c++) gtk_grid_attach(GTK_GRID(E.grid), header_label(heads[c]), c, 0, 1, 1);
    for (r = 0; r < E.nrows; r++) {
        grow *g = &E.rows[r];
        GtkWidget *btn = gtk_menu_button_new();
        GtkWidget *face = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
        GtkWidget *vbox = gtk_box_new(GTK_ORIENTATION_VERTICAL, 2);
        GtkWidget *keybox = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 4);

        g->enabled = gtk_check_button_new();
        g_signal_connect(g->enabled, "toggled", G_CALLBACK(on_enabled_toggled), GINT_TO_POINTER(r));

        g->name = gtk_button_new_with_label(E.info[r].name ? E.info[r].name : "");
        gtk_button_set_relief(GTK_BUTTON(g->name), GTK_RELIEF_NONE);
        gtk_widget_set_halign(g->name, GTK_ALIGN_START);
        g_signal_connect(g->name, "clicked", G_CALLBACK(on_select), GINT_TO_POINTER(r));

        /* the drop-down field: the selected roles as text + an arrow */
        g->roles_label = gtk_label_new("");
        gtk_label_set_xalign(GTK_LABEL(g->roles_label), 0.0f);
        gtk_label_set_ellipsize(GTK_LABEL(g->roles_label), PANGO_ELLIPSIZE_END);
        gtk_label_set_width_chars(GTK_LABEL(g->roles_label), 20);
        gtk_box_pack_start(GTK_BOX(face), g->roles_label, TRUE, TRUE, 0);
        gtk_box_pack_end(GTK_BOX(face), gtk_image_new_from_icon_name("pan-down-symbolic", GTK_ICON_SIZE_BUTTON),
                         FALSE, FALSE, 0);
        gtk_container_add(GTK_CONTAINER(btn), face);

        /* the list of ALL classes, a check box each */
        g->checks = g_new0(GtkWidget *, E.ncls ? E.ncls : 1);
        for (c = 0; c < E.ncls; c++) {
            g->checks[c] = gtk_check_button_new_with_label(kt_edit_class_name(e, c));
            g_signal_connect(g->checks[c], "toggled", G_CALLBACK(on_role_toggled),
                             GINT_TO_POINTER((r << 16) | c));
            gtk_box_pack_start(GTK_BOX(vbox), g->checks[c], FALSE, FALSE, 0);
        }
        gtk_container_set_border_width(GTK_CONTAINER(vbox), 8);
        g->popover = gtk_popover_new(btn);
        gtk_popover_set_modal(GTK_POPOVER(g->popover), TRUE);
        gtk_container_add(GTK_CONTAINER(g->popover), vbox);
        gtk_widget_show_all(vbox);
        g_signal_connect(g->popover, "key-press-event", G_CALLBACK(on_popover_key), NULL);
        gtk_menu_button_set_popover(GTK_MENU_BUTTON(btn), g->popover);
        g->roles_btn = btn;

        /* key reference: a colour dot + an entry (Enter or leaving it commits) */
        g->keydot = gtk_label_new(NULL);
        g->key = gtk_entry_new();
        gtk_entry_set_width_chars(GTK_ENTRY(g->key), 18);
        gtk_entry_set_placeholder_text(GTK_ENTRY(g->key), "no key set");
        g_signal_connect(g->key, "activate", G_CALLBACK(on_key_activate), GINT_TO_POINTER(r));
        g_signal_connect(g->key, "focus-out-event", G_CALLBACK(on_key_focus_out), GINT_TO_POINTER(r));
        gtk_box_pack_start(GTK_BOX(keybox), g->keydot, FALSE, FALSE, 0);
        gtk_box_pack_start(GTK_BOX(keybox), g->key, TRUE, TRUE, 0);
        g->keybox = keybox;

        g->status = cell_label();
        g->last = cell_label();
        g->context = cell_label();
        g->maxout = cell_label();
        g->ping = gtk_button_new_with_label("Ping");
        g_signal_connect(g->ping, "clicked", G_CALLBACK(on_ping), GINT_TO_POINTER(r));

        gtk_widget_set_margin_start(g->name, 6);
        gtk_widget_set_hexpand(btn, TRUE);
        gtk_grid_attach(GTK_GRID(E.grid), g->enabled, 0, r + 1, 1, 1);
        gtk_grid_attach(GTK_GRID(E.grid), g->name, 1, r + 1, 1, 1);
        gtk_grid_attach(GTK_GRID(E.grid), btn, 2, r + 1, 1, 1);
        gtk_grid_attach(GTK_GRID(E.grid), keybox, 3, r + 1, 1, 1);
        gtk_grid_attach(GTK_GRID(E.grid), g->status, 4, r + 1, 1, 1);
        gtk_grid_attach(GTK_GRID(E.grid), g->last, 5, r + 1, 1, 1);
        gtk_grid_attach(GTK_GRID(E.grid), g->context, 6, r + 1, 1, 1);
        gtk_grid_attach(GTK_GRID(E.grid), g->maxout, 7, r + 1, 1, 1);
        gtk_grid_attach(GTK_GRID(E.grid), g->ping, 8, r + 1, 1, 1);
    }
    gtk_widget_show_all(E.grid);
}

/* ---------------------------------------------------------------- window */

static void create_window(void)
{
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *top = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    GtkWidget *bottom = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *left = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *right = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);

    E.win = gtk_window_new(GTK_WINDOW_TOPLEVEL);
    gtk_window_set_title(GTK_WINDOW(E.win), "kiko - Edit models");
    gtk_window_set_default_size(GTK_WINDOW(E.win), 1140, 520);
    gtk_container_set_border_width(GTK_CONTAINER(box), 12);

    E.search = gtk_entry_new();
    gtk_entry_set_placeholder_text(GTK_ENTRY(E.search), "Search (name, upstream, backend, roles)");
    gtk_entry_set_width_chars(GTK_ENTRY(E.search), 26);
    g_signal_connect(E.search, "changed", G_CALLBACK(on_search_changed), NULL);
    E.count = gtk_label_new("");
    gtk_widget_set_halign(E.count, GTK_ALIGN_START);
    E.status = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(E.status), 0.0f);
    gtk_label_set_ellipsize(GTK_LABEL(E.status), PANGO_ELLIPSIZE_END);
    gtk_box_pack_start(GTK_BOX(top), gtk_label_new("Search:"), FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(top), E.search, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(top), E.count, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(top), E.status, TRUE, TRUE, 6);
    gtk_box_pack_start(GTK_BOX(box), top, FALSE, FALSE, 0);

    E.scroll = gtk_scrolled_window_new(NULL, NULL);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(E.scroll), GTK_POLICY_AUTOMATIC, GTK_POLICY_AUTOMATIC);
    E.grid = gtk_grid_new();
    gtk_grid_set_column_spacing(GTK_GRID(E.grid), 12);
    gtk_grid_set_row_spacing(GTK_GRID(E.grid), 6);
    gtk_container_set_border_width(GTK_CONTAINER(E.grid), 6);
    gtk_container_add(GTK_CONTAINER(E.scroll), E.grid);
    gtk_box_pack_start(GTK_BOX(box), E.scroll, TRUE, TRUE, 0);

    E.infoline = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(E.infoline), 0.0f);
    gtk_label_set_ellipsize(GTK_LABEL(E.infoline), PANGO_ELLIPSIZE_END);
    gtk_box_pack_start(GTK_BOX(box), E.infoline, FALSE, FALSE, 0);

    E.save = gtk_button_new_with_label("Save changes");
    E.cancel = gtk_button_new_with_label("Cancel");
    E.refresh = gtk_button_new_with_label("Refresh");
    E.pingall = gtk_button_new_with_label("Ping all");
    E.add = gtk_button_new_with_label("Add model...");
    E.editm = gtk_button_new_with_label("Edit...");
    E.del = gtk_button_new_with_label("Delete...");
    g_signal_connect(E.save, "clicked", G_CALLBACK(on_save), NULL);
    g_signal_connect(E.cancel, "clicked", G_CALLBACK(on_cancel), NULL);
    g_signal_connect(E.refresh, "clicked", G_CALLBACK(on_refresh), NULL);
    g_signal_connect(E.pingall, "clicked", G_CALLBACK(on_ping_all), NULL);
    g_signal_connect(E.add, "clicked", G_CALLBACK(on_add), NULL);
    g_signal_connect(E.editm, "clicked", G_CALLBACK(on_edit_model), NULL);
    g_signal_connect(E.del, "clicked", G_CALLBACK(on_delete), NULL);
    gtk_box_pack_start(GTK_BOX(left), E.save, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(left), E.cancel, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(left), E.refresh, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(left), E.pingall, FALSE, FALSE, 0);
    gtk_box_pack_end(GTK_BOX(right), E.del, FALSE, FALSE, 0);
    gtk_box_pack_end(GTK_BOX(right), E.editm, FALSE, FALSE, 0);
    gtk_box_pack_end(GTK_BOX(right), E.add, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(bottom), left, FALSE, FALSE, 0);
    gtk_box_pack_end(GTK_BOX(bottom), right, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(box), bottom, FALSE, FALSE, 0);
    gtk_container_add(GTK_CONTAINER(E.win), box);
    gtk_widget_show_all(box);
}

static void on_win_destroy(GtkWidget *w, gpointer data)
{
    int r;
    (void)w; (void)data;
    E.closing = 1;
    for (r = 0; r < E.rows_cap; r++) g_free(E.rows[r].checks);
    g_free(E.rows);
    E.rows = NULL;
    E.rows_cap = 0;
    info_free();
    classes_free();
    g_free(E.sig);
    E.sig = NULL;
    E.nrows = E.nb = E.sel = E.busy = 0;
    E.win = NULL;
    E.search = E.count = E.status = E.scroll = E.grid = NULL;
    E.infoline = NULL;
    E.save = E.cancel = E.refresh = E.pingall = E.add = E.editm = E.del = NULL;
    if (g_ev && g_ev->on_edit_closed) g_ev->on_edit_closed(g_ev->ctx);
    E.closing = 0;
}

/* ---------------------------------------------------------------- sync */

static void sync_values(const kt_edit *e)
{
    int r, c, busy = kt_edit_busy(e);
    char buf[300];
    E.busy = busy;

    for (r = 0; r < E.nrows; r++) {
        grow *g = &E.rows[r];
        row_info *s = &E.info[r];
        char *name;
        const char *dot;

        E.sync++;
        name = g_strdup_printf("%s%s%s", (r == E.sel) ? "\342\226\266 " : "", s->name ? s->name : "",
                               s->dirty ? " *" : "");
        gtk_button_set_label(GTK_BUTTON(g->name), name);
        g_free(name);
        gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(g->enabled), kt_edit_enabled(e, r) ? TRUE : FALSE);
        gtk_label_set_text(GTK_LABEL(g->roles_label), kt_edit_roles_text(e, r));
        for (c = 0; c < E.ncls; c++) {
            gchar *label = kt_edit_is_primary(e, r, c)
                               ? g_strdup_printf("%s  (primary)", kt_edit_class_name(e, c))
                               : g_strdup(kt_edit_class_name(e, c));
            gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(g->checks[c]), kt_edit_has_role(e, r, c) ? TRUE : FALSE);
            gtk_button_set_label(GTK_BUTTON(g->checks[c]), label);
            g_free(label);
        }
        if (!gtk_widget_has_focus(g->key))
            gtk_entry_set_text(GTK_ENTRY(g->key), s->key_ref ? s->key_ref : "");
        dot = s->key_state == KT_KEY_PRESENT ? C_GOOD : s->key_state == KT_KEY_MISSING ? C_BAD : C_NONE;
        {
            gchar *m = g_markup_printf_escaped("<span foreground=\"%s\">\342\227\217</span>", dot);
            gtk_label_set_markup(GTK_LABEL(g->keydot), m);
            g_free(m);
        }
        gtk_label_set_text(GTK_LABEL(g->status), s->status ? s->status : "");
        kt_edit_last_check(e, r, buf, sizeof buf);
        gtk_label_set_text(GTK_LABEL(g->last), buf);
        gtk_label_set_text(GTK_LABEL(g->context), kt_edit_model_context(e, r));
        gtk_label_set_text(GTK_LABEL(g->maxout), kt_edit_model_maxout(e, r));
        gtk_button_set_label(GTK_BUTTON(g->ping), kt_edit_pinging(e, r) ? "..." : "Ping");
        gtk_widget_set_sensitive(g->ping, !busy && !kt_edit_pinging(e, r));
        kt_edit_status_reason(e, r, buf, sizeof buf);
        gtk_widget_set_tooltip_text(g->last, buf);
        gtk_widget_set_tooltip_text(g->status, buf);
        gtk_widget_set_tooltip_text(g->key, s->key_text ? s->key_text : "");
        E.sync--;
    }

    gtk_label_set_text(GTK_LABEL(E.status), kt_edit_status(e));
    gtk_widget_set_sensitive(E.scroll, !busy);
    gtk_widget_set_sensitive(E.search, !busy);
    gtk_widget_set_sensitive(E.save, !busy);
    gtk_widget_set_sensitive(E.cancel, !busy);
    gtk_widget_set_sensitive(E.refresh, !busy);
    gtk_widget_set_sensitive(E.pingall, !busy);
    gtk_widget_set_sensitive(E.add, !busy);
    gtk_widget_set_sensitive(E.editm, !busy);
    gtk_widget_set_sensitive(E.del, !busy);
}

void gtk_edit_show(const kt_edit *e, int focus)
{
    int created = 0;
    gchar *sig;

    if (!E.win) {
        create_window();
        g_signal_connect(E.win, "destroy", G_CALLBACK(on_win_destroy), NULL);
        created = 1;
    }
    snapshot(e);
    sig = signature(e);
    if (!E.sig || strcmp(E.sig, sig) != 0) {
        g_free(E.sig);
        E.sig = sig;
        E.sync++;
        build_grid(e);
        E.sync--;
    } else {
        g_free(sig);
    }
    if (E.sel >= E.nrows) E.sel = -1;
    sync_values(e);
    apply_filter();
    update_info();

    if (created || focus) {
        gtk_widget_show(E.win);
        gtk_window_present(GTK_WINDOW(E.win));
    }
}

void gtk_edit_close(void)
{
    if (E.win) {
        E.closing = 1;
        gtk_widget_destroy(E.win);   /* the destroy handler resets the state */
    }
}
