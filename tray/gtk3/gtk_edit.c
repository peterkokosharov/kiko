/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 *
 * gtk_edit.c - the GTK3 "Edit models" window: a GtkGrid with one row per model - an Enabled GtkCheckButton, the
 * name, a Roles GtkMenuButton (shows the selected roles as text, primary first) whose GtkPopover lists ALL classes,
 * each with a GtkCheckButton, then Status / Context / Max out.  The popover is modal (a click outside or Esc closes
 * it), stays open while several boxes are ticked, and Enter closes it.  All rules live in the common core
 * (kt_edit.c); this file only renders the kt_edit getters and reports clicks through kt_events.
 * UNVERIFIED on a real GTK3 desktop: written without a GTK3 toolchain (compiled in CI / at home).
 */
#include "gtk_internal.h"

#include <string.h>

#include "kt_edit.h"

typedef struct {
    GtkWidget *enabled, *name, *roles_label, *popover, *status, *context, *maxout;
    GtkWidget **checks;      /* one per class */
} grow;

static struct {
    GtkWidget *win, *status, *scroll, *grid, *save, *cancel, *refresh;
    grow      *rows;
    int        nrows, ncls;
    gchar     *sig;          /* model names + class names of the last build: a change rebuilds the grid */
    int        sync;         /* > 0 while we set widgets ourselves: no events */
} E;

static const kt_events *g_ev;

void gtk_edit_set_events(const kt_events *events) { g_ev = events; }

/* ---------------------------------------------------------------- signals */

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

static void on_win_destroy(GtkWidget *w, gpointer data)
{
    int r;
    (void)w; (void)data;
    for (r = 0; r < E.nrows; r++) g_free(E.rows[r].checks);
    g_free(E.rows);
    g_free(E.sig);
    memset(&E, 0, sizeof E);
    if (g_ev && g_ev->on_edit_closed) g_ev->on_edit_closed(g_ev->ctx);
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
    return l;
}

static void clear_grid(void)
{
    int r;
    GList *kids = gtk_container_get_children(GTK_CONTAINER(E.grid));
    GList *k;
    for (k = kids; k; k = k->next) gtk_widget_destroy(GTK_WIDGET(k->data));
    g_list_free(kids);
    for (r = 0; r < E.nrows; r++) g_free(E.rows[r].checks);
    g_free(E.rows);
    E.rows = NULL;
    E.nrows = E.ncls = 0;
}

static void build_grid(const kt_edit *e)
{
    static const char *const heads[] = { "Enabled", "Name", "Roles", "Status", "Context", "Max out" };
    int r, c;

    clear_grid();
    E.nrows = kt_edit_nmodels(e);
    E.ncls = kt_edit_nclasses(e);
    E.rows = g_new0(grow, E.nrows ? E.nrows : 1);
    for (c = 0; c < 6; c++) gtk_grid_attach(GTK_GRID(E.grid), header_label(heads[c]), c, 0, 1, 1);
    for (r = 0; r < E.nrows; r++) {
        grow *g = &E.rows[r];
        GtkWidget *btn = gtk_menu_button_new();
        GtkWidget *face = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
        GtkWidget *vbox = gtk_box_new(GTK_ORIENTATION_VERTICAL, 2);

        g->enabled = gtk_check_button_new();
        g_signal_connect(g->enabled, "toggled", G_CALLBACK(on_enabled_toggled), GINT_TO_POINTER(r));
        g->name = cell_label();

        /* the drop-down field: selected roles as text + an arrow */
        g->roles_label = gtk_label_new("");
        gtk_label_set_xalign(GTK_LABEL(g->roles_label), 0.0f);
        gtk_label_set_ellipsize(GTK_LABEL(g->roles_label), PANGO_ELLIPSIZE_END);
        gtk_label_set_width_chars(GTK_LABEL(g->roles_label), 26);
        gtk_box_pack_start(GTK_BOX(face), g->roles_label, TRUE, TRUE, 0);
        gtk_box_pack_end(GTK_BOX(face), gtk_image_new_from_icon_name("pan-down-symbolic", GTK_ICON_SIZE_BUTTON),
                         FALSE, FALSE, 0);
        gtk_container_add(GTK_CONTAINER(btn), face);

        /* the list of ALL classes, a check box each */
        g->checks = g_new0(GtkWidget *, E.ncls ? E.ncls : 1);
        for (c = 0; c < E.ncls; c++) {
            g->checks[c] = gtk_check_button_new_with_label(kt_edit_class_name(e, c));
            g_signal_connect(g->checks[c], "toggled", G_CALLBACK(on_role_toggled), GINT_TO_POINTER((r << 16) | c));
            gtk_box_pack_start(GTK_BOX(vbox), g->checks[c], FALSE, FALSE, 0);
        }
        gtk_container_set_border_width(GTK_CONTAINER(vbox), 8);
        g->popover = gtk_popover_new(btn);
        gtk_popover_set_modal(GTK_POPOVER(g->popover), TRUE);
        gtk_container_add(GTK_CONTAINER(g->popover), vbox);
        gtk_widget_show_all(vbox);
        g_signal_connect(g->popover, "key-press-event", G_CALLBACK(on_popover_key), NULL);
        gtk_menu_button_set_popover(GTK_MENU_BUTTON(btn), g->popover);

        g->status = cell_label();
        g->context = cell_label();
        g->maxout = cell_label();
        gtk_widget_set_margin_start(g->name, 6);
        gtk_widget_set_hexpand(btn, TRUE);
        gtk_grid_attach(GTK_GRID(E.grid), g->enabled, 0, r + 1, 1, 1);
        gtk_grid_attach(GTK_GRID(E.grid), g->name, 1, r + 1, 1, 1);
        gtk_grid_attach(GTK_GRID(E.grid), btn, 2, r + 1, 1, 1);
        gtk_grid_attach(GTK_GRID(E.grid), g->status, 3, r + 1, 1, 1);
        gtk_grid_attach(GTK_GRID(E.grid), g->context, 4, r + 1, 1, 1);
        gtk_grid_attach(GTK_GRID(E.grid), g->maxout, 5, r + 1, 1, 1);
    }
    gtk_widget_show_all(E.grid);
}

/* ---------------------------------------------------------------- window */

static void create_window(void)
{
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);

    E.win = gtk_window_new(GTK_WINDOW_TOPLEVEL);
    gtk_window_set_title(GTK_WINDOW(E.win), "kiko - Edit models");
    gtk_window_set_default_size(GTK_WINDOW(E.win), 860, 460);
    g_signal_connect(E.win, "destroy", G_CALLBACK(on_win_destroy), NULL);
    gtk_container_set_border_width(GTK_CONTAINER(box), 12);

    E.status = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(E.status), 0.0f);
    gtk_label_set_ellipsize(GTK_LABEL(E.status), PANGO_ELLIPSIZE_END);
    gtk_box_pack_start(GTK_BOX(box), E.status, FALSE, FALSE, 0);

    E.scroll = gtk_scrolled_window_new(NULL, NULL);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(E.scroll), GTK_POLICY_AUTOMATIC, GTK_POLICY_AUTOMATIC);
    E.grid = gtk_grid_new();
    gtk_grid_set_column_spacing(GTK_GRID(E.grid), 14);
    gtk_grid_set_row_spacing(GTK_GRID(E.grid), 6);
    gtk_container_set_border_width(GTK_CONTAINER(E.grid), 6);
    gtk_container_add(GTK_CONTAINER(E.scroll), E.grid);
    gtk_box_pack_start(GTK_BOX(box), E.scroll, TRUE, TRUE, 0);

    E.save = gtk_button_new_with_label("Save changes");
    E.cancel = gtk_button_new_with_label("Cancel");
    E.refresh = gtk_button_new_with_label("Refresh");
    g_signal_connect(E.save, "clicked", G_CALLBACK(on_save), NULL);
    g_signal_connect(E.cancel, "clicked", G_CALLBACK(on_cancel), NULL);
    g_signal_connect(E.refresh, "clicked", G_CALLBACK(on_refresh), NULL);
    gtk_box_pack_start(GTK_BOX(row), E.save, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(row), E.cancel, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(row), E.refresh, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(box), row, FALSE, FALSE, 0);
    gtk_container_add(GTK_CONTAINER(E.win), box);
    gtk_widget_show_all(box);
}

void gtk_edit_show(const kt_edit *e, int focus)
{
    int r, c, created = 0, busy = kt_edit_busy(e);
    gchar *sig;

    if (!E.win) {
        create_window();
        created = 1;
    }
    sig = signature(e);
    if (!E.sig || strcmp(E.sig, sig) != 0) {
        E.sync++;
        build_grid(e);
        E.sync--;
        g_free(E.sig);
        E.sig = sig;
    } else {
        g_free(sig);
    }

    E.sync++;
    for (r = 0; r < E.nrows; r++) {
        grow *g = &E.rows[r];
        gchar *name = g_strdup_printf("%s%s", kt_edit_model_name(e, r), kt_edit_row_dirty(e, r) ? " *" : "");
        gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(g->enabled), kt_edit_enabled(e, r) ? TRUE : FALSE);
        gtk_label_set_text(GTK_LABEL(g->name), name);
        g_free(name);
        gtk_label_set_text(GTK_LABEL(g->roles_label), kt_edit_roles_text(e, r));
        gtk_label_set_text(GTK_LABEL(g->status), kt_edit_model_status(e, r));
        gtk_label_set_text(GTK_LABEL(g->context), kt_edit_model_context(e, r));
        gtk_label_set_text(GTK_LABEL(g->maxout), kt_edit_model_maxout(e, r));
        for (c = 0; c < E.ncls; c++) {
            gchar *label = kt_edit_is_primary(e, r, c)
                               ? g_strdup_printf("%s  (primary)", kt_edit_class_name(e, c))
                               : g_strdup(kt_edit_class_name(e, c));
            gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(g->checks[c]), kt_edit_has_role(e, r, c) ? TRUE : FALSE);
            gtk_button_set_label(GTK_BUTTON(g->checks[c]), label);
            g_free(label);
        }
    }
    E.sync--;

    gtk_label_set_text(GTK_LABEL(E.status), kt_edit_status(e));
    gtk_widget_set_sensitive(E.scroll, !busy);
    gtk_widget_set_sensitive(E.save, !busy);
    gtk_widget_set_sensitive(E.cancel, !busy);
    gtk_widget_set_sensitive(E.refresh, !busy);
    if (created || focus) {
        gtk_widget_show(E.win);
        gtk_window_present(GTK_WINDOW(E.win));
    }
}

void gtk_edit_close(void)
{
    if (E.win) gtk_widget_destroy(E.win);   /* the destroy handler resets the state */
}
