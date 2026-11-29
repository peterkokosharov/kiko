/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-opus-5-5
 *
 * win_model.c - the "Add model" / "Edit model" dialog of the Edit models window.  One window, top to bottom:
 * Name, Upstream model id, Backend (a drop-down list of the backends kiko knows), Key NAME with a line that says
 * whether a key is stored under it (plus "Open Credential Manager"; the dialog never asks for the key itself),
 * Context and Max out, the Roles (one tick box per class, the primary marked), Enabled, Ping after save, a message
 * line and Save / Cancel.  The Edit models window is disabled while the dialog is open.
 *
 * All rules (checks, the JSON bodies, which calls run) live in the common core (kt_model_form.c, kt_model_ops.c);
 * this file shows the fields, reads them back and reports Save / key checks through kt_events.  UI thread only.
 */
#include "win_internal.h"

#include <commctrl.h>
#include <shellapi.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "kt_model_form.h"
#include "kt_util.h"

#define MODEL_CLASS L"KikoTrayModelDialog"
#define MAX_BACKENDS 64

enum { ID_ALIAS = 401, ID_UP, ID_BACKEND, ID_KEY, ID_KEYSTATE, ID_CRED, ID_CTX, ID_MAX, ID_ROLES, ID_ENABLED, ID_PING,
       ID_MSG, ID_SAVE, ID_CANCEL };

#define C_GOOD RGB(0x15, 0x80, 0x3d)
#define C_BAD  RGB(0xb9, 0x1c, 0x1c)
#define C_INFO RGB(0x37, 0x41, 0x51)

typedef struct {
    HWND   hwnd, owner;
    HWND   alias, up, backend, key, keystate, cred, ctx, max, roles, enabled, ping, msg, save, cancel;
    HFONT  font;
    int    font_owned;
    UINT   dpi;
    int    is_edit, busy;
    kt_model_form before;
    kt_mf_backend backends[MAX_BACKENDS];
    int    nb;
    char **cls;               /* UTF-8 class names */
    int    ncls;
    char   asked[112];        /* the key reference of the last check sent */
    COLORREF key_color, msg_color;
} model_dlg;

static HINSTANCE        g_hinst;
static const kt_events *g_events;
static model_dlg        d;
static int              g_registered;

static int px(int v) { return MulDiv(v, (int)(d.dpi ? d.dpi : 96), 96); }

/* ---------------------------------------------------------------- small helpers */

static void set_msg(const char *text, COLORREF c)
{
    d.msg_color = c;
    wu_set_text(d.msg, text);
}

static void set_keystate(const char *text, COLORREF c)
{
    d.key_color = c;
    wu_set_text(d.keystate, text);
}

static void read_text(HWND h, char *dst, size_t sz)
{
    char *s = wu_get_text(h);
    snprintf(dst, sz, "%s", s ? s : "");
    free(s);
}

static const kt_mf_backend *chosen_backend(void)
{
    int i = (int)SendMessageW(d.backend, CB_GETCURSEL, 0, 0);
    if (i < 0) return NULL;
    i = (int)SendMessageW(d.backend, CB_GETITEMDATA, (WPARAM)i, 0);
    return (i >= 0 && i < d.nb) ? &d.backends[i] : NULL;
}

static void free_classes(void)
{
    int i;
    for (i = 0; d.cls && i < d.ncls; i++) free(d.cls[i]);
    free(d.cls);
    d.cls = NULL;
    d.ncls = 0;
}

/* ---------------------------------------------------------------- the key line */

static void key_refresh(void)
{
    kt_model_form f;
    const kt_mf_backend *b = chosen_backend();
    char ref[112], line[300];
    memset(&f, 0, sizeof f);
    read_text(d.key, f.key_name, sizeof f.key_name);
    if (b) snprintf(f.profile, sizeof f.profile, "%s", b->profile);
    if (!f.key_name[0]) {
        d.asked[0] = '\0';
        if (!b) { set_keystate("Choose a backend first.", C_INFO); return; }
        if (!b->key_name[0]) { set_keystate("Empty: the backend needs no key.", C_INFO); return; }
        snprintf(line, sizeof line, "Empty: the backend's own key %s is used (%s).", b->key_name,
                 b->key_present ? "found" : "not found - add it in the Credential Manager");
        set_keystate(line, b->key_present ? C_GOOD : C_BAD);
        return;
    }
    if (kt_mf_check_key_name(f.key_name, line, sizeof line) != 0) { d.asked[0] = '\0'; set_keystate(line, C_BAD); return; }
    kt_mf_key_ref(&f, ref, sizeof ref);
    if (strcmp(ref, d.asked) == 0) return;          /* already asked; the answer shows (or will) */
    snprintf(d.asked, sizeof d.asked, "%s", ref);
    set_keystate("checking the Credential Manager...", C_INFO);
    if (g_events && g_events->on_model_key_check) g_events->on_model_key_check(g_events->ctx, ref);
}

static void key_answer(const kt_model_result *r)
{
    char line[360], prof[16];
    const kt_mf_backend *b = chosen_backend();
    if (!r->key_ref || strcmp(r->key_ref, d.asked) != 0) return;   /* an older question */
    snprintf(prof, sizeof prof, "%s", (b && b->profile[0]) ? b->profile : "KIKO_IDENTITY");
    if (!r->ok) {
        snprintf(line, sizeof line, "Could not check the key: %s", r->message ? r->message : "?");
        set_keystate(line, C_INFO);
    } else if (r->key_present) {
        set_keystate("Key found in the Windows Credential Manager.", C_GOOD);
    } else {
        snprintf(line, sizeof line, "No key stored under this NAME yet. Add it: Open Credential Manager, generic "
                                    "credential KIKO/%s/%s.", prof, kt_mf_ref_name(r->key_ref));
        set_keystate(line, C_BAD);
    }
}

/* ---------------------------------------------------------------- fill and read back */

static void fill_backends(const char *current)
{
    int i, sel = -1;
    SendMessageW(d.backend, CB_RESETCONTENT, 0, 0);
    for (i = 0; i < d.nb; i++) {
        char label[120];
        wchar_t *w;
        int at;
        snprintf(label, sizeof label, "%s%s%s%s", d.backends[i].name, d.backends[i].profile[0] ? "   (" : "",
                 d.backends[i].profile, d.backends[i].profile[0] ? ")" : "");
        w = kt_win_widen(label);
        at = (int)SendMessageW(d.backend, CB_ADDSTRING, 0, (LPARAM)(w ? w : L"?"));
        free(w);
        if (at < 0) continue;
        SendMessageW(d.backend, CB_SETITEMDATA, (WPARAM)at, (LPARAM)i);
        if (current && strcmp(current, d.backends[i].name) == 0) sel = at;
    }
    if (sel >= 0) SendMessageW(d.backend, CB_SETCURSEL, (WPARAM)sel, 0);
}

static void fill_roles(const kt_model_form *f)
{
    char prim[64];
    int c;
    kt_mf_primary(f, prim, sizeof prim);
    for (c = 0; c < d.ncls; c++) {
        char label[96];
        wchar_t *w;
        snprintf(label, sizeof label, "%s%s", d.cls[c], (d.is_edit && strcmp(d.cls[c], prim) == 0) ? "   (primary)" : "");
        w = kt_win_widen(label);
        wu_lv_put_item(d.roles, c, w);
        free(w);
        wu_lv_set_check(d.roles, c, kt_mf_has_role(f, d.cls[c]));
    }
}

static void fill(const kt_model_form *f)
{
    wu_set_text(d.alias, f->alias);
    wu_set_text(d.up, f->upstream);
    fill_backends(f->backend);
    wu_set_text(d.key, f->key_name);
    wu_set_text(d.ctx, f->context);
    wu_set_text(d.max, f->maxout);
    fill_roles(f);
    SendMessageW(d.enabled, BM_SETCHECK, f->enabled ? BST_CHECKED : BST_UNCHECKED, 0);
    SendMessageW(d.ping, BM_SETCHECK, f->ping ? BST_CHECKED : BST_UNCHECKED, 0);
}

static void read_form(kt_model_form *f)
{
    const kt_mf_backend *b = chosen_backend();
    unsigned char *ticks = (unsigned char *)calloc((size_t)(d.ncls ? d.ncls : 1), 1);
    int c;
    *f = d.before;
    read_text(d.alias, f->alias, sizeof f->alias);
    read_text(d.up, f->upstream, sizeof f->upstream);
    read_text(d.key, f->key_name, sizeof f->key_name);
    read_text(d.ctx, f->context, sizeof f->context);
    read_text(d.max, f->maxout, sizeof f->maxout);
    if (b) {
        snprintf(f->backend, sizeof f->backend, "%s", b->name);
        snprintf(f->profile, sizeof f->profile, "%s", b->profile);
    } else if (d.nb > 0 || !d.is_edit) {
        f->backend[0] = '\0';                       /* nothing chosen */
    }
    if (ticks) {
        for (c = 0; c < d.ncls; c++) ticks[c] = (unsigned char)wu_lv_get_check(d.roles, c);
        kt_mf_set_roles(f, (const char *const *)d.cls, ticks, d.ncls);
        free(ticks);
    }
    f->enabled = SendMessageW(d.enabled, BM_GETCHECK, 0, 0) == BST_CHECKED;
    f->ping = SendMessageW(d.ping, BM_GETCHECK, 0, 0) == BST_CHECKED;
}

/* ---------------------------------------------------------------- save / close */

static HWND field_of(int which)
{
    switch (which) {
    case KT_MF_F_ALIAS: return d.alias;
    case KT_MF_F_UPSTREAM: return d.up;
    case KT_MF_F_BACKEND: return d.backend;
    case KT_MF_F_KEY: return d.key;
    case KT_MF_F_CONTEXT: return d.ctx;
    case KT_MF_F_MAXOUT: return d.max;
    default: return d.roles;
    }
}

static void on_save(void)
{
    kt_model_form now;
    char err[300];
    int bad;
    if (d.busy) return;
    read_form(&now);
    bad = kt_mf_validate(&now, NULL, err, sizeof err);   /* the presenter checks again, with the model list */
    if (bad != KT_MF_OK) {
        set_msg(err, C_BAD);
        MessageBeep(MB_ICONWARNING);
        SetFocus(field_of(bad));
        return;
    }
    d.busy = 1;
    EnableWindow(d.save, FALSE);
    set_msg(now.enabled ? "Saving... (switching on sends a test question first: up to 40 s)" : "Saving...", C_INFO);
    if (g_events && g_events->on_model_save) g_events->on_model_save(g_events->ctx, &now, d.is_edit ? &d.before : NULL);
}

void wm_close(void)
{
    HWND h = d.hwnd, owner = d.owner;
    if (!h) return;
    d.hwnd = NULL;
    if (owner && IsWindow(owner)) {
        EnableWindow(owner, TRUE);                   /* first: the focus goes back to the Edit models window */
        SetActiveWindow(owner);
    }
    DestroyWindow(h);
}

static void destroy_state(void)
{
    if (d.font && d.font_owned) DeleteObject(d.font);
    free_classes();
    memset(&d, 0, sizeof d);
}

void wm_done(const kt_model_result *r)
{
    if (!d.hwnd || !r) return;
    if (r->kind == KT_MR_KEY) { key_answer(r); return; }
    if (r->kind != KT_MR_SAVE || !d.busy) return;
    d.busy = 0;
    EnableWindow(d.save, TRUE);
    if (r->ok) { wm_close(); return; }               /* the Edit models status line shows the outcome */
    set_msg(r->message ? r->message : "Not saved.", C_BAD);
    MessageBeep(MB_ICONWARNING);
}

static LRESULT CALLBACK model_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_CTLCOLORSTATIC:
        if ((HWND)lp == d.keystate || (HWND)lp == d.msg) {
            SetTextColor((HDC)wp, (HWND)lp == d.msg ? d.msg_color : d.key_color);
            SetBkMode((HDC)wp, TRANSPARENT);
            return (LRESULT)GetSysColorBrush(COLOR_BTNFACE);
        }
        break;
    case WM_COMMAND:
        if (HIWORD(wp) == EN_CHANGE && d.msg_color == C_BAD && !d.busy) set_msg("", C_INFO);   /* the user fixes it */
        switch (LOWORD(wp)) {
        case ID_SAVE: case IDOK: if (HIWORD(wp) == BN_CLICKED) on_save(); return 0;
        case ID_CANCEL: case IDCANCEL: if (HIWORD(wp) == BN_CLICKED) wm_close(); return 0;
        case ID_CRED:
            if (HIWORD(wp) == BN_CLICKED)   /* fixed strings, nothing from the network (as the Keys dialog) */
                ShellExecuteW(NULL, L"open", L"control.exe", L"/name Microsoft.CredentialManager", NULL, SW_SHOWNORMAL);
            return 0;
        case ID_KEY: if (HIWORD(wp) == EN_KILLFOCUS) key_refresh(); break;
        case ID_BACKEND: if (HIWORD(wp) == CBN_SELCHANGE) { d.asked[0] = '\0'; key_refresh(); } return 0;
        default: break;
        }
        break;
    case WM_CLOSE:
        wm_close();
        return 0;
    case WM_DESTROY:
        if (d.owner && IsWindow(d.owner)) EnableWindow(d.owner, TRUE);
        return 0;
    case WM_NCDESTROY:                               /* after the children: the font is no longer used */
        destroy_state();
        break;
    default:
        break;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

/* ---------------------------------------------------------------- creation */

static HWND ctl(const wchar_t *cls, const wchar_t *text, DWORD style, DWORD ex, int id, int x, int y, int w, int h)
{
    HWND c = CreateWindowExW(ex, cls, text, WS_CHILD | WS_VISIBLE | style, px(x), px(y), px(w), px(h), d.hwnd,
                             (HMENU)(UINT_PTR)id, g_hinst, NULL);
    if (c) SendMessageW(c, WM_SETFONT, (WPARAM)d.font, TRUE);
    return c;
}

static HWND label(const wchar_t *text, int x, int y, int w)
{
    return ctl(L"STATIC", text, SS_LEFT | SS_NOPREFIX, 0, -1, x, y + 3, w, 20);
}

static HWND edit(int id, int x, int y, int w, int limit)
{
    HWND e = ctl(L"EDIT", L"", WS_TABSTOP | WS_BORDER | ES_AUTOHSCROLL, 0, id, x, y, w, 24);
    if (e) SendMessageW(e, EM_SETLIMITTEXT, (WPARAM)limit, 0);
    return e;
}

static void create_fields(void)
{
    const DWORD chk = WS_TABSTOP | BS_AUTOCHECKBOX;
    label(L"Name:", 16, 16, 140);           d.alias = edit(ID_ALIAS, 160, 16, 380, 64);
    label(L"Upstream model id:", 16, 50, 140); d.up = edit(ID_UP, 160, 50, 380, 200);
    label(L"Backend:", 16, 84, 140);
    d.backend = ctl(WC_COMBOBOXW, L"", WS_TABSTOP | WS_VSCROLL | CBS_DROPDOWNLIST, 0, ID_BACKEND, 160, 84, 380, 300);
    label(L"Key NAME:", 16, 118, 140);      d.key = edit(ID_KEY, 160, 118, 200, 64);
    d.cred = ctl(L"BUTTON", L"Open Credential Manager", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_CRED, 370, 117, 170, 26);
    d.keystate = ctl(L"STATIC", L"", SS_LEFT | SS_NOPREFIX, 0, ID_KEYSTATE, 160, 148, 380, 36);
    ctl(L"STATIC", L"Only the NAME of the key, never the key itself. Empty = the backend's own key.",
        SS_LEFT | SS_NOPREFIX, 0, -1, 160, 186, 380, 36);
    label(L"Context (tokens):", 16, 226, 140); d.ctx = edit(ID_CTX, 160, 226, 120, 20);
    label(L"Max out:", 300, 226, 70);       d.max = edit(ID_MAX, 370, 226, 120, 20);
    label(L"For example 128000 or 128k. Empty = not known.", 160, 254, 380);
    label(L"Roles:", 16, 284, 140);
    d.roles = ctl(WC_LISTVIEWW, L"", WS_TABSTOP | WS_BORDER | LVS_REPORT | LVS_NOCOLUMNHEADER | LVS_SINGLESEL
                  | LVS_SHOWSELALWAYS, 0, ID_ROLES, 160, 284, 380, 150);
    d.enabled = ctl(L"BUTTON", L"Enabled (kiko first sends a test question; no answer = it stays off)", chk, 0,
                    ID_ENABLED, 160, 442, 380, 22);
    d.ping = ctl(L"BUTTON", L"Ping after save", chk, 0, ID_PING, 160, 466, 380, 22);
    d.msg = ctl(L"STATIC", L"", SS_LEFT | SS_NOPREFIX, 0, ID_MSG, 16, 494, 524, 40);
    d.save = ctl(L"BUTTON", L"Save", WS_TABSTOP | BS_DEFPUSHBUTTON, 0, ID_SAVE, 330, 540, 100, 30);
    d.cancel = ctl(L"BUTTON", L"Cancel", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_CANCEL, 440, 540, 100, 30);
}

static int register_class(void)
{
    WNDCLASSEXW wc;
    if (g_registered) return 0;
    memset(&wc, 0, sizeof wc);
    wc.cbSize = sizeof wc;
    wc.lpfnWndProc = model_proc;
    wc.hInstance = g_hinst;
    wc.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_ARROW);
    wc.hIcon = (HICON)LoadImageW(g_hinst, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXICON),
                                 GetSystemMetrics(SM_CYICON), LR_DEFAULTCOLOR);
    wc.hbrBackground = (HBRUSH)(COLOR_BTNFACE + 1);
    wc.lpszClassName = MODEL_CLASS;
    if (!RegisterClassExW(&wc) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS) return -1;
    g_registered = 1;
    return 0;
}

static int copy_classes(const char *const *classes, int ncls)
{
    int c;
    d.cls = (char **)calloc((size_t)(ncls ? ncls : 1), sizeof *d.cls);
    if (!d.cls) return -1;
    for (c = 0; c < ncls; c++)
        if (!(d.cls[d.ncls++] = kt_strdup(classes[c]))) return -1;
    return 0;
}

/* Centre over the owner, inside its monitor's work area. */
static void place(int w, int h, int *x, int *y)
{
    RECT o, work;
    MONITORINFO mi;
    memset(&mi, 0, sizeof mi);
    mi.cbSize = sizeof mi;
    GetWindowRect(d.owner, &o);
    *x = (o.left + o.right - w) / 2;
    *y = (o.top + o.bottom - h) / 2;
    if (GetMonitorInfoW(MonitorFromWindow(d.owner, MONITOR_DEFAULTTONEAREST), &mi)) {
        work = mi.rcWork;
        if (*x + w > work.right) *x = work.right - w;
        if (*y + h > work.bottom) *y = work.bottom - h;
        if (*x < work.left) *x = work.left;
        if (*y < work.top) *y = work.top;
    }
}

int wm_open(HWND owner, const wm_open_args *a)
{
    RECT rc = { 0, 0, 0, 0 };
    int x, y, w, h;
    if (d.hwnd) { SetForegroundWindow(d.hwnd); return 0; }
    if (register_class() != 0 || !a || !a->form) return -1;
    memset(&d, 0, sizeof d);
    d.owner = owner;
    d.is_edit = a->form->orig[0] != '\0';
    d.before = *a->form;
    d.nb = a->nbackends > MAX_BACKENDS ? MAX_BACKENDS : a->nbackends;
    if (d.nb > 0) memcpy(d.backends, a->backends, (size_t)d.nb * sizeof d.backends[0]);
    if (d.nb == 0 && a->form->backend[0]) {          /* an older kiko lists no backends: keep the model's own */
        snprintf(d.backends[0].name, sizeof d.backends[0].name, "%s", a->form->backend);
        snprintf(d.backends[0].profile, sizeof d.backends[0].profile, "%s", a->form->profile);
        d.nb = 1;
    }
    d.key_color = d.msg_color = C_INFO;
    if (copy_classes(a->classes, a->nclasses) != 0) { destroy_state(); return -1; }
    d.dpi = wd_dpi_for_window(owner);
    rc.right = px(556);
    rc.bottom = px(586);
    AdjustWindowRectEx(&rc, WS_CAPTION | WS_SYSMENU, FALSE, WS_EX_DLGMODALFRAME);
    w = rc.right - rc.left;
    h = rc.bottom - rc.top;
    place(w, h, &x, &y);
    d.hwnd = CreateWindowExW(WS_EX_DLGMODALFRAME, MODEL_CLASS, d.is_edit ? L"kiko - Edit model" : L"kiko - Add model",
                             WS_CAPTION | WS_SYSMENU | WS_POPUP, x, y, w, h, owner, NULL, g_hinst, NULL);
    if (!d.hwnd) { destroy_state(); return -1; }
    d.font = wd_create_message_font(d.dpi);
    d.font_owned = d.font != NULL;
    if (!d.font) d.font = (HFONT)GetStockObject(DEFAULT_GUI_FONT);
    create_fields();
    SendMessageW(d.roles, LVM_SETEXTENDEDLISTVIEWSTYLE, LVS_EX_CHECKBOXES | LVS_EX_FULLROWSELECT,
                 LVS_EX_CHECKBOXES | LVS_EX_FULLROWSELECT);
    wu_lv_add_column(d.roles, 0, L"", px(350));
    fill(a->form);
    if (d.nb == 0) set_msg("kiko listed no backends (an older kiko?): the model cannot be saved here.", C_BAD);
    EnableWindow(owner, FALSE);
    ShowWindow(d.hwnd, SW_SHOW);
    SetFocus(d.alias);
    key_refresh();
    return 0;
}

void wm_init(HINSTANCE hinst) { g_hinst = hinst; }
void wm_set_events(const kt_events *events) { g_events = events; }
int  wm_is_open(void) { return d.hwnd != NULL; }

int wm_is_message(MSG *msg)
{
    if (!d.hwnd || !msg->hwnd || (msg->hwnd != d.hwnd && !IsChild(d.hwnd, msg->hwnd))) return 0;
    if (msg->message == WM_KEYDOWN && msg->wParam == VK_ESCAPE && !SendMessageW(d.backend, CB_GETDROPPEDSTATE, 0, 0)) {
        wm_close();
        return 1;
    }
    return IsDialogMessageW(d.hwnd, msg) ? 1 : 0;
}
