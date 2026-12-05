/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: nvidia-nemotron-3-ultra, claude-sonnet-5-5
 * gtk_internal.h - shared declarations of the GTK3 layer (one tray instance per process).
 */
#ifndef GTK_INTERNAL_H
#define GTK_INTERNAL_H

#include <gtk/gtk.h>

#include "kt_edit.h"
#include "kt_model_form.h"
#include "kt_presenter.h"
#include "kt_view.h"

/* gtk_view.c: fills *out; 0 = ok.  Must be called after gtk_init. */
int  gtk_view_create(kt_view *out);
void gtk_view_destroy(void);

/* gtk_edit.c: the "Edit models" window (Enabled, roles drop-down, key reference, ping, search,
 * Add / Edit / Delete). */
void       gtk_edit_set_events(const kt_events *events);
void       gtk_edit_show(const kt_edit *e, int focus);   /* create, or re-sync (and raise when focus) */
void       gtk_edit_close(void);
GtkWidget *gtk_edit_window(void);                        /* the window, or NULL (the model dialog's parent) */
void       gtk_edit_model_done(const kt_model_result *r);/* a DELETE answer (last_of_role asks once more) */

/* gtk_model.c: the "Add model" / "Edit model" dialog of the Edit models window. */
void gtk_model_set_events(const kt_events *events);
int  gtk_model_open(const kt_model_form *form, const kt_mf_backend *backends, int nbackends,
                    const char *const *classes, int nclasses);   /* 0 = shown (or already open) */
void gtk_model_done(const kt_model_result *r);                    /* SAVE and KEY answers */
void gtk_model_close(void);

/* gtk_exchange.c: the "Export / Import" window (formats, dry run, apply, doctor; standard file dialogs). */
void gtk_exchange_set_events(const kt_events *events);
void gtk_exchange_show(void);
void gtk_exchange_done(const kt_exchange_result *r);
void gtk_exchange_close(void);

/* gtk_host.c: `systemctl --user start|stop|restart kiko-lite` (blocking; worker thread). */
int  gtk_host_service(void *ctx, kt_action action, char *msg, size_t msgsz);

#endif
