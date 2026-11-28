/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: nvidia-nemotron-3-ultra, claude-sonnet-5-5
 * gtk_internal.h - shared declarations of the GTK3 layer (one tray instance per process).
 */
#ifndef GTK_INTERNAL_H
#define GTK_INTERNAL_H

#include <gtk/gtk.h>

#include "kt_edit.h"
#include "kt_presenter.h"
#include "kt_view.h"

/* gtk_view.c: fills *out; 0 = ok.  Must be called after gtk_init. */
int  gtk_view_create(kt_view *out);
void gtk_view_destroy(void);

/* gtk_edit.c: the "Edit models" window (roles drop-down with a check box per class, Enabled check box). */
void gtk_edit_set_events(const kt_events *events);
void gtk_edit_show(const kt_edit *e, int focus);   /* create, or re-sync (and raise when focus) */
void gtk_edit_close(void);

/* gtk_host.c: `systemctl --user start|stop|restart kiko-lite` (blocking; worker thread). */
int  gtk_host_service(void *ctx, kt_action action, char *msg, size_t msgsz);

#endif
