/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: unknown (before 2026-11-24), claude-sonnet-5-5, claude-opus-5-5
 * win_internal.h - shared declarations of the Win32 GUI layer (one tray instance per process).
 */
#ifndef WIN_INTERNAL_H
#define WIN_INTERNAL_H

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <winsock2.h>
#include <windows.h>

#include "kt_backend_form.h"
#include "kt_edit.h"
#include "kt_model_form.h"
#include "kt_presenter.h"
#include "kt_view.h"

#ifndef WM_DPICHANGED
#define WM_DPICHANGED 0x02E0   /* older SDK headers */
#endif

/* UTF-8 <-> UTF-16 helpers.  Results are malloc'd; NULL on failure. */
wchar_t *kt_win_widen(const char *utf8);
wchar_t *kt_win_widen_crlf(const char *utf8);   /* also turns every LF into CR LF (for EDIT controls) */
char    *kt_win_narrow(const wchar_t *wide);

/* win_view.c: the tray icon, hidden window, menu and message loop. */
int  win_view_create(HINSTANCE hinst, kt_view *out);   /* 0 = ok */
void win_view_destroy(void);
void win_view_set_port(int port);   /* the kiko port in use (env, ini or default); before claim_single_instance */

/* win_dialogs.c: native dialog windows. */
int  wd_init(HINSTANCE hinst);
void wd_set_events(const kt_events *events);
void wd_show(const kt_dialog *d);                       /* create, or update + re-focus */
void wd_close_all(void);
int  wd_is_dialog_message(MSG *msg);                    /* 1 = consumed (keyboard navigation) */
UINT wd_dpi_for_window(HWND hwnd);
HFONT wd_create_message_font(UINT dpi);                 /* Segoe UI 9pt scaled for dpi (caller deletes); NULL on failure */

/* win_edit.c: the "Edit models" window (Enabled check box, Roles / Key cells with one editor at a time, Ping). */
int  we_init(HINSTANCE hinst);
void we_set_events(const kt_events *events);
void we_show(const kt_edit *e, int focus);              /* create, or re-sync (and raise when focus) */
void we_close(void);
int  we_is_message(MSG *msg);                           /* 1 = consumed (keyboard navigation) */

/* win_exchange.c: the "Export / Import" window (formats, dry run, apply, doctor; standard file dialogs). */
int  wx_init(HINSTANCE hinst);
void wx_set_events(const kt_events *events);
void wx_show(void);                                     /* create, or raise */
void wx_done(const kt_exchange_result *r);              /* a result of kt_events.on_exchange */
void wx_close(void);
int  wx_is_message(MSG *msg);                           /* 1 = consumed (keyboard navigation) */

/* win_util.c: ListView and drawing helpers (UI thread). */
void  wu_lv_set_textw(HWND lv, int item, int sub, const wchar_t *text);
void  wu_lv_set_check(HWND lv, int item, int on);
int   wu_lv_get_check(HWND lv, int item);
void  wu_lv_add_column(HWND lv, int idx, const wchar_t *name, int width);
void  wu_lv_put_item(HWND lv, int item, const wchar_t *text);      /* insert or replace column 0 */
void  wu_fill(HDC dc, const RECT *rc, COLORREF c);
void  wu_frame(HDC dc, const RECT *rc, COLORREF c, int thickness);
void  wu_draw_key(HDC dc, int x, int cy, int size, int pen_width, COLORREF color);
char *wu_get_text(HWND h);                                         /* UTF-8, malloc'd */
void  wu_set_text(HWND h, const char *utf8);

/* win_model.c: the Add / Edit model dialog (modal over the Edit models window). */
typedef struct {
    const kt_model_form        *form;      /* filled in (orig = "" for a new model) */
    const kt_mf_backend         *backends;
    int                         nbackends;
    const char *const          *classes;   /* UTF-8 class names, in kiko's order */
    int                         nclasses;
} wm_open_args;
void wm_init(HINSTANCE hinst);
void wm_set_events(const kt_events *events);
int  wm_open(HWND owner, const wm_open_args *a);   /* 0 = shown (or already open) */
void wm_done(const kt_model_result *r);            /* SAVE and KEY answers */
void wm_close(void);
int  wm_is_open(void);
int  wm_is_message(MSG *msg);                      /* 1 = consumed (keyboard navigation) */
/* win_delete.c: "Delete..." - ask, delete, ask again on 409 last_of_role (then force). */
void wdel_set_events(const kt_events *events);
void wdel_ask(HWND owner, const char *name);
void wdel_done(const kt_model_result *r);          /* DELETE answers */

/* win_providers.c: the "Providers" window (kiko backends: list, Add / Edit / Delete, Test, Start / Stop). */
void wp_init(HINSTANCE hinst);
void wp_set_events(const kt_events *events);
void wp_show(const kt_bklist *list, const char *status, int focus);   /* create, or re-sync (raise when focus) */
void wp_done(const kt_prov_result *r);                                /* the answer of every kt_events.on_prov_* call */
void wp_close(void);
int  wp_is_message(MSG *msg);                                         /* 1 = consumed (keyboard navigation) */
/* win_provform.c: the Add / Edit provider dialog (modal over the Providers window). */
void wpf_init(HINSTANCE hinst);
void wpf_set_events(const kt_events *events);
int  wpf_open(HWND owner, const kt_bk_form *form, const char *key_state);   /* 0 = shown (or already open) */
void wpf_done(const kt_prov_result *r);                                /* SAVE answers */
void wpf_close(void);
int  wpf_is_open(void);
int  wpf_is_message(MSG *msg);                                         /* 1 = consumed (keyboard navigation) */

/* win_host.c: start/stop kiko as a child process. */
void win_host_init(const wchar_t *command_line);
int  win_host_service(void *ctx, kt_action action, char *msg, size_t msgsz);
void win_host_shutdown(void);

#endif
