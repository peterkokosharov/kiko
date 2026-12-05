/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 *
 * gtk_exchange.c - the GTK3 "Export / Import" window (tray menu "Export / Import...").  Same steps
 * and texts as the Windows tray and the tk wizard, on one page:
 *   - Export: pick the format, "Export and save as..." asks for a file (standard GTK Save dialog), the
 *     presenter fetches GET /kiko/v1/export?format=..., this file writes it.
 *   - Import: "Pick file and preview..." (standard GTK Open dialog) reads the file and runs a dry run
 *     (POST /kiko/v1/import?dry_run=1): the list shows what would change; "Apply" (enabled only after an
 *     error-free dry run that changes something) sends it with dry_run=0.  Changing an option drops the
 *     preview and runs it again.
 *   - Doctor: GET /kiko/v1/doctor (no live ping here; Ping all in Edit models pings every model).
 * Key values never travel: the server writes key NAMES only and refuses a file that carries a value.
 * The HTTP calls run on the presenter's worker (kt_events.on_exchange); results come back as
 * exchange_done.  UI thread only.
 */
#include "gtk_internal.h"

#include <string.h>

#include "kt_exchange.h"

#define MAX_FILE (4u * 1024u * 1024u)

#define C_GOOD "#15803d"
#define C_BAD  "#b91c1c"
#define C_INFO "#374151"

enum { MODE_EXPORT = 0, MODE_IMPORT, MODE_DOCTOR };

typedef struct {
    GtkWidget *win, *r_export, *r_import, *r_doctor, *fmt, *retarget, *prune;
    GtkWidget *action, *apply, *file, *result, *msg, *note;
    int    busy, can_apply, data_fmt, msg_bad;
    char  *data;
    size_t len;
    char  *save_path;
} ex_win;

static ex_win           X;
static const kt_events *g_ev;

void gtk_exchange_set_events(const kt_events *events) { g_ev = events; }

/* ---------------------------------------------------------------- small helpers */

static void set_msg(const char *text, const char *color)
{
    gchar *m;
    if (!X.msg) return;
    X.msg_bad = strcmp(color, C_BAD) == 0;
    m = g_markup_printf_escaped("<span foreground=\"%s\">%s</span>", color, text ? text : "");
    gtk_label_set_markup(GTK_LABEL(X.msg), m);
    g_free(m);
}

static void set_result(const char *text)
{
    GtkTextBuffer *b;
    if (!X.result) return;
    b = gtk_text_view_get_buffer(GTK_TEXT_VIEW(X.result));
    gtk_text_buffer_set_text(b, text ? text : "", -1);
}

static int mode(void)
{
    if (X.r_import && gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(X.r_import))) return MODE_IMPORT;
    if (X.r_doctor && gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(X.r_doctor))) return MODE_DOCTOR;
    return MODE_EXPORT;
}

static int fmt_index(void)
{
    int i = X.fmt ? gtk_combo_box_get_active(GTK_COMBO_BOX(X.fmt)) : 0;
    return (i >= 0 && i < KT_EX_NFORMATS) ? i : 0;
}

static void drop_file(void)
{
    g_free(X.data);
    X.data = NULL;
    X.len = 0;
    X.can_apply = 0;
    if (X.file) gtk_label_set_text(GTK_LABEL(X.file), "");
}

/* ---------------------------------------------------------------- window state */

static void sync_controls(void)
{
    int m = mode(), busy = X.busy;

    if (!X.win) return;
    gtk_widget_set_visible(X.retarget, m == MODE_IMPORT ? TRUE : FALSE);
    gtk_widget_set_visible(X.prune, m == MODE_IMPORT ? TRUE : FALSE);
    gtk_widget_set_visible(X.apply, m == MODE_IMPORT ? TRUE : FALSE);
    gtk_widget_set_visible(X.file, m == MODE_IMPORT ? TRUE : FALSE);
    gtk_widget_set_sensitive(X.fmt, m != MODE_DOCTOR && !busy);
    gtk_button_set_label(GTK_BUTTON(X.action), m == MODE_EXPORT ? "Export and save as..."
                                  : m == MODE_IMPORT ? "Pick file and preview..." : "Run doctor");
    gtk_widget_set_sensitive(X.action, !busy);
    gtk_widget_set_sensitive(X.apply, !busy && X.can_apply);
    gtk_widget_set_sensitive(X.r_export, !busy);
    gtk_widget_set_sensitive(X.r_import, !busy);
    gtk_widget_set_sensitive(X.r_doctor, !busy);
}

static void ex_send(kt_ex_action action)
{
    kt_exchange_req rq;

    if (!g_ev || !g_ev->on_exchange || X.busy) return;
    memset(&rq, 0, sizeof rq);
    rq.action = action;
    rq.fmt = kt_exchange_format_id(action == KT_EX_EXPORT ? fmt_index() : X.data_fmt);
    rq.data = X.data;
    rq.len = X.len;
    rq.retarget = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(X.retarget)) ? 1 : 0;
    rq.prune = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(X.prune)) ? 1 : 0;
    X.busy = 1;
    if (action == KT_EX_APPLY) X.can_apply = 0;   /* an applied import is not applied twice */
    sync_controls();
    set_msg(action == KT_EX_EXPORT ? "exporting..." : action == KT_EX_PREVIEW
            ? "checking the file (dry run, nothing is written)..." : action == KT_EX_APPLY ? "applying..."
            : "checking...", C_INFO);
    g_ev->on_exchange(g_ev->ctx, &rq);
}

/* ---------------------------------------------------------------- file dialogs */

static void add_filter(GtkWidget *dlg, int f)
{
    GtkFileFilter *ff = gtk_file_filter_new();
    if (f == 0) {
        gtk_file_filter_set_name(ff, "kiko XML (*.xml)");
        gtk_file_filter_add_pattern(ff, "*.xml");
    } else {
        gtk_file_filter_set_name(ff, "YAML (*.yaml, *.yml)");
        gtk_file_filter_add_pattern(ff, "*.yaml");
        gtk_file_filter_add_pattern(ff, "*.yml");
    }
    gtk_file_chooser_add_filter(GTK_FILE_CHOOSER(dlg), ff);
    ff = gtk_file_filter_new();
    gtk_file_filter_set_name(ff, "All files");
    gtk_file_filter_add_pattern(ff, "*");
    gtk_file_chooser_add_filter(GTK_FILE_CHOOSER(dlg), ff);
}

static char *with_ext(const char *path, int f)
{
    const char *base = strrchr(path, '/');
    base = base ? base + 1 : path;
    if (strchr(base, '.')) return g_strdup(path);
    return g_strdup_printf("%s.%s", path, f == 0 ? "xml" : "yaml");
}

static void do_export(void)
{
    int f = fmt_index();
    GtkWidget *dlg = gtk_file_chooser_dialog_new("Export models", GTK_WINDOW(X.win),
                                                 GTK_FILE_CHOOSER_ACTION_SAVE,
                                                 "_Cancel", GTK_RESPONSE_CANCEL, "_Save", GTK_RESPONSE_ACCEPT, NULL);
    gtk_file_chooser_set_do_overwrite_confirmation(GTK_FILE_CHOOSER(dlg), TRUE);
    gtk_file_chooser_set_current_name(GTK_FILE_CHOOSER(dlg), kt_exchange_default_name(f));
    add_filter(dlg, f);
    if (gtk_dialog_run(GTK_DIALOG(dlg)) == GTK_RESPONSE_ACCEPT) {
        gchar *path = gtk_file_chooser_get_filename(GTK_FILE_CHOOSER(dlg));
        g_free(X.save_path);
        X.save_path = with_ext(path ? path : "", f);
        g_free(path);
        gtk_widget_destroy(dlg);
        ex_send(KT_EX_EXPORT);
    } else {
        gtk_widget_destroy(dlg);
        set_msg("export cancelled", C_INFO);
    }
}

static void do_import_pick(void)
{
    int f = fmt_index(), guess;
    GtkWidget *dlg = gtk_file_chooser_dialog_new("Import models", GTK_WINDOW(X.win),
                                                 GTK_FILE_CHOOSER_ACTION_OPEN,
                                                 "_Cancel", GTK_RESPONSE_CANCEL, "_Open", GTK_RESPONSE_ACCEPT, NULL);
    gchar *path, *base, *label, *contents = NULL;
    gsize len = 0;
    GError *err = NULL;

    add_filter(dlg, f);
    if (gtk_dialog_run(GTK_DIALOG(dlg)) != GTK_RESPONSE_ACCEPT) {
        gtk_widget_destroy(dlg);
        return;
    }
    path = gtk_file_chooser_get_filename(GTK_FILE_CHOOSER(dlg));
    gtk_widget_destroy(dlg);
    if (!path) return;

    drop_file();
    set_result("");
    if (!g_file_get_contents(path, &contents, &len, &err)) {
        set_msg(err && err->message ? err->message : "cannot open the file", C_BAD);
        g_clear_error(&err);
        g_free(path);
        sync_controls();
        return;
    }
    if (len > MAX_FILE) {
        g_free(contents);
        set_msg("the file is larger than 4 MiB", C_BAD);
        g_free(path);
        sync_controls();
        return;
    }
    X.data = contents;
    X.len = len;
    X.data_fmt = f;
    base = g_path_get_basename(path);
    label = g_strdup_printf("File: %s (%lu bytes)", base, (unsigned long)len);
    gtk_label_set_text(GTK_LABEL(X.file), label);
    g_free(label);
    g_free(base);
    guess = kt_exchange_guess_format(path);
    g_free(path);
    ex_send(KT_EX_PREVIEW);
    if (guess >= 0 && guess != f) {
        char note[240];
        g_snprintf(note, sizeof note, "checking...  Note: the name looks like %s, but the chosen format is %s",
                   kt_exchange_format_label(guess), kt_exchange_format_label(f));
        set_msg(note, C_INFO);
    }
}

/* ---------------------------------------------------------------- signals */

static void on_mode_toggled(GtkToggleButton *b, gpointer data)
{
    (void)data;
    if (!gtk_toggle_button_get_active(b) || !X.win) return;
    set_msg("", C_INFO);
    sync_controls();
}

static void on_format_changed(GtkComboBox *b, gpointer data)
{
    (void)b; (void)data;
    if (X.busy || !X.win) return;
    if (X.data) {                       /* the file was picked for another format */
        drop_file();
        set_result("");
        set_msg("format changed: pick the file again", C_INFO);
    }
    sync_controls();
}

static void on_options_changed(GtkToggleButton *b, gpointer data)
{
    (void)b; (void)data;
    if (X.busy || !X.win) return;
    X.can_apply = 0;                    /* the preview was made with other options */
    sync_controls();
    if (X.data) ex_send(KT_EX_PREVIEW);
}

static void on_action(GtkButton *b, gpointer data)
{
    (void)b; (void)data;
    if (X.busy) return;
    if (mode() == MODE_EXPORT) do_export();
    else if (mode() == MODE_IMPORT) do_import_pick();
    else ex_send(KT_EX_DOCTOR);
}

static void on_apply(GtkButton *b, gpointer data)
{
    (void)b; (void)data;
    if (X.can_apply && X.data && !X.busy) ex_send(KT_EX_APPLY);
}

static void on_close(GtkButton *b, gpointer data)
{
    (void)b; (void)data;
    if (X.win) gtk_widget_destroy(X.win);
}

static gboolean on_key_press(GtkWidget *w, GdkEventKey *ev, gpointer data)
{
    (void)w; (void)data;
    if (ev->keyval == GDK_KEY_Escape) {
        if (X.win) gtk_widget_destroy(X.win);
        return TRUE;
    }
    return FALSE;
}

static void on_destroy(GtkWidget *w, gpointer data)
{
    (void)w; (void)data;
    g_free(X.data);
    g_free(X.save_path);
    memset(&X, 0, sizeof X);   /* a late exchange_done finds no window and is dropped */
}

/* ---------------------------------------------------------------- window */

static int create_window(void)
{
    GtkWidget *box, *top, *fmtrow, *actrow, *bottom, *scroll;
    int f;

    X.win = gtk_window_new(GTK_WINDOW_TOPLEVEL);
    gtk_window_set_title(GTK_WINDOW(X.win), "kiko - Export / Import");
    gtk_window_set_default_size(GTK_WINDOW(X.win), 780, 600);
    gtk_window_set_position(GTK_WINDOW(X.win), GTK_WIN_POS_CENTER);
    g_signal_connect(X.win, "destroy", G_CALLBACK(on_destroy), NULL);
    g_signal_connect(X.win, "key-press-event", G_CALLBACK(on_key_press), NULL);

    box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    gtk_container_set_border_width(GTK_CONTAINER(box), 12);

    top = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_pack_start(GTK_BOX(top), gtk_label_new("What do you want to do?"), FALSE, FALSE, 0);
    X.r_export = gtk_radio_button_new_with_label(NULL, "Export");
    X.r_import = gtk_radio_button_new_with_label_from_widget(GTK_RADIO_BUTTON(X.r_export), "Import");
    X.r_doctor = gtk_radio_button_new_with_label_from_widget(GTK_RADIO_BUTTON(X.r_export), "Doctor");
    g_signal_connect(X.r_export, "toggled", G_CALLBACK(on_mode_toggled), NULL);
    g_signal_connect(X.r_import, "toggled", G_CALLBACK(on_mode_toggled), NULL);
    g_signal_connect(X.r_doctor, "toggled", G_CALLBACK(on_mode_toggled), NULL);
    gtk_box_pack_start(GTK_BOX(top), X.r_export, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(top), X.r_import, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(top), X.r_doctor, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(box), top, FALSE, FALSE, 0);

    fmtrow = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_pack_start(GTK_BOX(fmtrow), gtk_label_new("File format:"), FALSE, FALSE, 0);
    X.fmt = gtk_combo_box_text_new();
    for (f = 0; f < KT_EX_NFORMATS; f++)
        gtk_combo_box_text_append_text(GTK_COMBO_BOX_TEXT(X.fmt), kt_exchange_format_label(f));
    gtk_combo_box_set_active(GTK_COMBO_BOX(X.fmt), 0);
    g_signal_connect(X.fmt, "changed", G_CALLBACK(on_format_changed), NULL);
    gtk_box_pack_start(GTK_BOX(fmtrow), X.fmt, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(box), fmtrow, FALSE, FALSE, 0);

    X.retarget = gtk_check_button_new_with_label(
        "re-point existing models (allow_retarget; they are changed and left disabled)");
    X.prune = gtk_check_button_new_with_label("delete models that are not in the file");
    g_signal_connect(X.retarget, "toggled", G_CALLBACK(on_options_changed), NULL);
    g_signal_connect(X.prune, "toggled", G_CALLBACK(on_options_changed), NULL);
    gtk_box_pack_start(GTK_BOX(box), X.retarget, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(box), X.prune, FALSE, FALSE, 0);

    actrow = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    X.action = gtk_button_new_with_label("Export and save as...");
    X.apply = gtk_button_new_with_label("Apply");
    X.file = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(X.file), 0.0f);
    gtk_label_set_ellipsize(GTK_LABEL(X.file), PANGO_ELLIPSIZE_MIDDLE);
    gtk_widget_set_hexpand(X.file, TRUE);
    g_signal_connect(X.action, "clicked", G_CALLBACK(on_action), NULL);
    g_signal_connect(X.apply, "clicked", G_CALLBACK(on_apply), NULL);
    gtk_box_pack_start(GTK_BOX(actrow), X.action, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(actrow), X.apply, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(actrow), X.file, TRUE, TRUE, 0);
    gtk_box_pack_start(GTK_BOX(box), actrow, FALSE, FALSE, 0);

    X.note = gtk_label_new("No key value is ever in an exported file; an imported file may not carry one.");
    gtk_label_set_xalign(GTK_LABEL(X.note), 0.0f);
    gtk_label_set_line_wrap(GTK_LABEL(X.note), TRUE);
    gtk_box_pack_start(GTK_BOX(box), X.note, FALSE, FALSE, 0);

    scroll = gtk_scrolled_window_new(NULL, NULL);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(scroll), GTK_POLICY_AUTOMATIC, GTK_POLICY_AUTOMATIC);
    X.result = gtk_text_view_new();
    gtk_text_view_set_editable(GTK_TEXT_VIEW(X.result), FALSE);
    gtk_text_view_set_cursor_visible(GTK_TEXT_VIEW(X.result), FALSE);
    gtk_text_view_set_monospace(GTK_TEXT_VIEW(X.result), TRUE);
    gtk_text_view_set_wrap_mode(GTK_TEXT_VIEW(X.result), GTK_WRAP_WORD_CHAR);
    gtk_container_add(GTK_CONTAINER(scroll), X.result);
    gtk_box_pack_start(GTK_BOX(box), scroll, TRUE, TRUE, 0);

    bottom = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    X.msg = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(X.msg), 0.0f);
    gtk_label_set_ellipsize(GTK_LABEL(X.msg), PANGO_ELLIPSIZE_END);
    gtk_widget_set_hexpand(X.msg, TRUE);
    {
        GtkWidget *close = gtk_button_new_with_label("Close");
        g_signal_connect(close, "clicked", G_CALLBACK(on_close), NULL);
        gtk_box_pack_start(GTK_BOX(bottom), X.msg, TRUE, TRUE, 0);
        gtk_box_pack_end(GTK_BOX(bottom), close, FALSE, FALSE, 0);
    }
    gtk_box_pack_start(GTK_BOX(box), bottom, FALSE, FALSE, 0);

    gtk_container_add(GTK_CONTAINER(X.win), box);
    gtk_widget_show_all(X.win);
    sync_controls();
    return 0;
}

/* ---------------------------------------------------------------- public API */

void gtk_exchange_show(void)
{
    if (!X.win && create_window() != 0) return;
    gtk_window_present(GTK_WINDOW(X.win));
}

void gtk_exchange_done(const kt_exchange_result *r)
{
    if (!X.win || !r) return;          /* the window was closed meanwhile */
    X.busy = 0;
    switch (r->action) {
    case KT_EX_EXPORT:
        if (!r->ok) {
            set_msg(r->message ? r->message : "export failed", C_BAD);
        } else {
            GError *err = NULL;
            if (!X.save_path || !g_file_set_contents(X.save_path, r->data ? r->data : "", (gssize)r->len, &err)) {
                set_msg(err && err->message ? err->message
                                            : "cannot write the file (is it open in another program?)", C_BAD);
                g_clear_error(&err);
            } else {
                gchar *m = g_strdup_printf("%lu bytes written to %s", (unsigned long)r->len, X.save_path);
                set_msg(m, C_GOOD);
                g_free(m);
            }
        }
        break;
    case KT_EX_PREVIEW:
        set_result(r->text);
        X.can_apply = r->can_apply && X.data != NULL;
        set_msg(r->message, C_INFO);
        break;
    case KT_EX_APPLY:
        set_result(r->text);
        X.can_apply = 0;
        set_msg(r->message, C_INFO);
        break;
    case KT_EX_DOCTOR:
        if (r->text && r->text[0]) set_result(r->text);
        set_msg(r->message, C_INFO);
        break;
    default:
        break;
    }
    sync_controls();
}

void gtk_exchange_close(void)
{
    if (X.win) gtk_widget_destroy(X.win);
}
