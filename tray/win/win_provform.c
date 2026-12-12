/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 *
 * win_provform.c - the "Add provider" / "Edit provider" dialog of the Providers window.  One window, top to bottom:
 * From catalogue (Add only), Name (fixed when editing), Kind, Provider type, Base URL, Profile, Key (a NAME or a
 * reference; the dialog never asks for the key itself), Launcher and Port (managed gateways), Note, the five tick
 * boxes, a message line and Save / Cancel.  The Providers window is disabled while the dialog is open.
 *
 * All rules (checks, the JSON bodies, which calls run) live in the common core (kt_backend_form.c, kt_backend_ops.c);
 * this file shows the fields, reads them back and reports Save through kt_events.  UI thread only.
 */
#include "win_internal.h"

#include <commctrl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "kt_backend_form.h"

#define PF_CLASS L"KikoTrayProviderForm"

enum { ID_CAT = 601, ID_NAME, ID_KIND, ID_PTYPE, ID_URL, ID_PROFILE, ID_KEY, ID_LAUNCHER, ID_PORT, ID_NOTE, ID_CONF,
       ID_ENVKEYS, ID_MANAGED, ID_AUTOSTART, ID_ENABLED, ID_MSG, ID_SAVE, ID_CANCEL };

#define C_BAD  RGB(0xb9, 0x1c, 0x1c)
#define C_INFO RGB(0x37, 0x41, 0x51)

static const char *const KINDS[] = { "provider", "openai_compat", "local_proxy", "cli_gateway" };
static const char *const PROFILES[] = { "", "WORK", "PERSONAL", "FREE" };

typedef struct {
    HWND  hwnd, owner;
    HWND  cat, name, kind, ptype, url, profile, key, launcher, port, note, conf, envkeys, managed, autostart, enabled,
          msg, save, cancel;
    HFONT font;
    int   font_owned;
    UINT  dpi;
    int   is_edit, busy;
    kt_bk_form before;
    char  extra_kind[20];     /* a kind this tray does not know (a newer kiko): kept as an extra list item */
    COLORREF msg_color;
} pf_dlg;

static HINSTANCE        g_hinst;
static const kt_events *g_events;
static pf_dlg           d;
static int              g_registered;

static int px(int v) { return MulDiv(v, (int)(d.dpi ? d.dpi : 96), 96); }

static void set_msg(const char *text, COLORREF c)
{
    d.msg_color = c;
    wu_set_text(d.msg, text);
}

static void read_text(HWND h, char *dst, size_t sz)
{
    char *s = wu_get_text(h);
    snprintf(dst, sz, "%s", s ? s : "");
    free(s);
}

static void add_items(HWND combo, const char *const *items, int n, const char *first_label)
{
    int i;
    if (first_label) {
        wchar_t *w = kt_win_widen(first_label);
        SendMessageW(combo, CB_ADDSTRING, 0, (LPARAM)(w ? w : L""));
        free(w);
    }
    for (i = 0; i < n; i++) {
        wchar_t *w = kt_win_widen(items[i][0] ? items[i] : "(none)");
        SendMessageW(combo, CB_ADDSTRING, 0, (LPARAM)(w ? w : L""));
        free(w);
    }
}

static void select_item(HWND combo, const char *const *items, int n, const char *value, int offset)
{
    int i;
    for (i = 0; i < n; i++)
        if (strcmp(items[i], value ? value : "") == 0) { SendMessageW(combo, CB_SETCURSEL, (WPARAM)(i + offset), 0); return; }
    SendMessageW(combo, CB_SETCURSEL, (WPARAM)offset, 0);
}

static int catalogue_choice(void)   /* index into the catalogue, or -1 = custom */
{
    int i = d.cat ? (int)SendMessageW(d.cat, CB_GETCURSEL, 0, 0) : 0;
    return i > 0 ? i - 1 : -1;
}

/* With a catalogue entry chosen kiko fills in everything but the name: grey the other fields. */
static void sync_enabled(void)
{
    BOOL on = catalogue_choice() < 0;
    HWND w[] = { d.kind, d.ptype, d.url, d.profile, d.key, d.launcher, d.port, d.note, d.conf, d.envkeys, d.managed,
                 d.autostart, d.enabled };
    size_t i;
    for (i = 0; i < sizeof w / sizeof w[0]; i++) EnableWindow(w[i], on);
}

static void fill(const kt_bk_form *f)
{
    wu_set_text(d.name, f->name);
    if (d.extra_kind[0]) SendMessageW(d.kind, CB_SETCURSEL, 4, 0);
    else select_item(d.kind, KINDS, 4, f->kind, 0);
    wu_set_text(d.ptype, f->provider_type);
    wu_set_text(d.url, f->base_url);
    select_item(d.profile, PROFILES, 4, f->profile, 0);
    wu_set_text(d.key, f->key);
    wu_set_text(d.launcher, f->launcher);
    wu_set_text(d.port, f->port);
    wu_set_text(d.note, f->note);
    SendMessageW(d.conf, BM_SETCHECK, f->confidential_ok ? BST_CHECKED : BST_UNCHECKED, 0);
    SendMessageW(d.envkeys, BM_SETCHECK, f->allow_env_keys ? BST_CHECKED : BST_UNCHECKED, 0);
    SendMessageW(d.managed, BM_SETCHECK, f->managed ? BST_CHECKED : BST_UNCHECKED, 0);
    SendMessageW(d.autostart, BM_SETCHECK, f->autostart ? BST_CHECKED : BST_UNCHECKED, 0);
    SendMessageW(d.enabled, BM_SETCHECK, f->enabled ? BST_CHECKED : BST_UNCHECKED, 0);
}

static int checked(HWND h) { return SendMessageW(h, BM_GETCHECK, 0, 0) == BST_CHECKED; }

static void read_form(kt_bk_form *f)
{
    int k = (int)SendMessageW(d.kind, CB_GETCURSEL, 0, 0), p = (int)SendMessageW(d.profile, CB_GETCURSEL, 0, 0), c;
    *f = d.before;
    read_text(d.name, f->name, sizeof f->name);
    snprintf(f->kind, sizeof f->kind, "%s", (k >= 0 && k < 4) ? KINDS[k] : (k == 4 ? d.extra_kind : ""));
    read_text(d.ptype, f->provider_type, sizeof f->provider_type);
    read_text(d.url, f->base_url, sizeof f->base_url);
    snprintf(f->profile, sizeof f->profile, "%s", (p >= 0 && p < 4) ? PROFILES[p] : "");
    read_text(d.key, f->key, sizeof f->key);
    read_text(d.launcher, f->launcher, sizeof f->launcher);
    read_text(d.port, f->port, sizeof f->port);
    read_text(d.note, f->note, sizeof f->note);
    f->confidential_ok = checked(d.conf);
    f->allow_env_keys = checked(d.envkeys);
    f->managed = checked(d.managed);
    f->autostart = checked(d.autostart);
    f->enabled = checked(d.enabled);
    c = d.is_edit ? -1 : catalogue_choice();
    f->from_catalogue = c >= 0;
    if (c >= 0) snprintf(f->name, sizeof f->name, "%s", kt_bk_catalogue_name(c));
}

static HWND field_of(int which)
{
    switch (which) {
    case KT_BK_F_NAME: return d.name;
    case KT_BK_F_KIND: return d.kind;
    case KT_BK_F_PTYPE: return d.ptype;
    case KT_BK_F_URL: return d.url;
    case KT_BK_F_PROFILE: return d.profile;
    case KT_BK_F_KEY: return d.key;
    case KT_BK_F_LAUNCHER: return d.launcher;
    case KT_BK_F_PORT: return d.port;
    case KT_BK_F_NOTE: return d.note;
    default: return d.conf;
    }
}

static void on_save(void)
{
    kt_bk_form now;
    char err[300];
    int bad;
    if (d.busy) return;
    read_form(&now);
    bad = kt_bk_validate(&now, NULL, err, sizeof err);   /* the presenter checks again, with the provider list */
    if (bad != KT_BK_OK) {
        set_msg(err, C_BAD);
        MessageBeep(MB_ICONWARNING);
        SetFocus(field_of(bad));
        return;
    }
    d.busy = 1;
    EnableWindow(d.save, FALSE);
    set_msg("Saving...", C_INFO);
    if (g_events && g_events->on_prov_save) g_events->on_prov_save(g_events->ctx, &now, d.is_edit ? &d.before : NULL);
}

void wpf_close(void)
{
    HWND h = d.hwnd, owner = d.owner;
    if (!h) return;
    d.hwnd = NULL;
    if (owner && IsWindow(owner)) {
        EnableWindow(owner, TRUE);                   /* first: the focus goes back to the Providers window */
        SetActiveWindow(owner);
    }
    DestroyWindow(h);
}

void wpf_done(const kt_prov_result *r)
{
    if (!d.hwnd || !r || r->kind != KT_PR_SAVE || !d.busy) return;
    d.busy = 0;
    EnableWindow(d.save, TRUE);
    if (r->ok) { wpf_close(); return; }              /* the Providers status line shows the outcome */
    set_msg(r->message ? r->message : "Not saved.", C_BAD);
    MessageBeep(MB_ICONWARNING);
}

static LRESULT CALLBACK pf_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_CTLCOLORSTATIC:
        if ((HWND)lp == d.msg) {
            SetTextColor((HDC)wp, d.msg_color);
            SetBkMode((HDC)wp, TRANSPARENT);
            return (LRESULT)GetSysColorBrush(COLOR_BTNFACE);
        }
        break;
    case WM_COMMAND:
        if (HIWORD(wp) == EN_CHANGE && d.msg_color == C_BAD && !d.busy) set_msg("", C_INFO);   /* the user fixes it */
        switch (LOWORD(wp)) {
        case ID_SAVE: case IDOK: if (HIWORD(wp) == BN_CLICKED) on_save(); return 0;
        case ID_CANCEL: case IDCANCEL: if (HIWORD(wp) == BN_CLICKED) wpf_close(); return 0;
        case ID_CAT:
            if (HIWORD(wp) == CBN_SELCHANGE) {
                int c = catalogue_choice();
                if (c >= 0) wu_set_text(d.name, kt_bk_catalogue_name(c));
                SendMessageW(d.name, EM_SETREADONLY, c >= 0, 0);
                sync_enabled();
            }
            return 0;
        default: break;
        }
        break;
    case WM_CLOSE:
        wpf_close();
        return 0;
    case WM_DESTROY:
        if (d.owner && IsWindow(d.owner)) EnableWindow(d.owner, TRUE);
        return 0;
    case WM_NCDESTROY:
        if (d.font && d.font_owned) DeleteObject(d.font);
        memset(&d, 0, sizeof d);
        break;
    default:
        break;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

static HWND ctl(const wchar_t *cls, const wchar_t *text, DWORD style, DWORD ex, int id, int x, int y, int w, int h)
{
    HWND c = CreateWindowExW(ex, cls, text, WS_CHILD | WS_VISIBLE | style, px(x), px(y), px(w), px(h), d.hwnd,
                             (HMENU)(UINT_PTR)id, g_hinst, NULL);
    if (c) SendMessageW(c, WM_SETFONT, (WPARAM)d.font, TRUE);
    return c;
}

static HWND label(const wchar_t *text, int y)
{
    return ctl(L"STATIC", text, SS_LEFT | SS_NOPREFIX, 0, -1, 16, y + 3, 140, 20);
}

static HWND edit(int id, int y, int w, int limit)
{
    HWND e = ctl(L"EDIT", L"", WS_TABSTOP | WS_BORDER | ES_AUTOHSCROLL, 0, id, 160, y, w, 24);
    if (e) SendMessageW(e, EM_SETLIMITTEXT, (WPARAM)limit, 0);
    return e;
}

static HWND combo(int id, int y, int w)
{
    return ctl(WC_COMBOBOXW, L"", WS_TABSTOP | WS_VSCROLL | CBS_DROPDOWNLIST, 0, id, 160, y, w, 300);
}

static void create_fields(const char *key_state)
{
    const DWORD chk = WS_TABSTOP | BS_AUTOCHECKBOX;
    wchar_t *ks = kt_win_widen(key_state && key_state[0] ? key_state : "");
    label(L"From catalogue:", 16);          if (!d.is_edit) d.cat = combo(ID_CAT, 16, 380);
    label(L"Name:", 48);                    d.name = edit(ID_NAME, 48, 380, 32);
    label(L"Kind:", 80);                    d.kind = combo(ID_KIND, 80, 200);
    label(L"Provider type:", 112);          d.ptype = edit(ID_PTYPE, 112, 200, 24);
    label(L"Base URL:", 144);               d.url = edit(ID_URL, 144, 380, 230);
    label(L"Profile:", 176);                d.profile = combo(ID_PROFILE, 176, 200);
    label(L"Key (NAME or reference):", 208); d.key = edit(ID_KEY, 208, 380, 111);
    ctl(L"STATIC", ks ? ks : L"", SS_LEFT | SS_NOPREFIX, 0, -1, 160, 236, 380, 18);
    ctl(L"STATIC", L"Only the NAME of the key (e.g. NVIDIA_API_KEY) or /free/NAME, env:NAME - never the key itself.",
        SS_LEFT | SS_NOPREFIX, 0, -1, 160, 254, 380, 34);
    free(ks);
    label(L"Launcher:", 292);               d.launcher = edit(ID_LAUNCHER, 292, 100, 15);
    ctl(L"STATIC", L"Port:", SS_LEFT | SS_NOPREFIX, 0, -1, 284, 295, 50, 20);
    d.port = edit(ID_PORT, 292, 100, 11);
    SetWindowPos(d.port, NULL, px(340), px(292), px(90), px(24), SWP_NOZORDER);
    label(L"Note:", 324);                   d.note = edit(ID_NOTE, 324, 380, 500);
    d.conf = ctl(L"BUTTON", L"Confidential OK (off = may log or train on data)", chk, 0, ID_CONF,
                 160, 358, 390, 22);
    d.envkeys = ctl(L"BUTTON", L"Allow env keys", chk, 0, ID_ENVKEYS, 160, 380, 180, 22);
    d.managed = ctl(L"BUTTON", L"Managed by kiko (cli_gateway)", chk, 0, ID_MANAGED, 160, 402, 220, 22);
    d.autostart = ctl(L"BUTTON", L"Autostart", chk, 0, ID_AUTOSTART, 390, 402, 150, 22);
    d.enabled = ctl(L"BUTTON", L"Enabled", chk, 0, ID_ENABLED, 160, 424, 180, 22);
    d.msg = ctl(L"STATIC", L"", SS_LEFT | SS_NOPREFIX, 0, ID_MSG, 16, 452, 524, 40);
    d.save = ctl(L"BUTTON", L"Save", WS_TABSTOP | BS_DEFPUSHBUTTON, 0, ID_SAVE, 330, 498, 100, 30);
    d.cancel = ctl(L"BUTTON", L"Cancel", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_CANCEL, 440, 498, 100, 30);
}

static int register_class(void)
{
    WNDCLASSEXW wc;
    if (g_registered) return 0;
    memset(&wc, 0, sizeof wc);
    wc.cbSize = sizeof wc;
    wc.lpfnWndProc = pf_proc;
    wc.hInstance = g_hinst;
    wc.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_ARROW);
    wc.hIcon = (HICON)LoadImageW(g_hinst, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXICON),
                                 GetSystemMetrics(SM_CYICON), LR_DEFAULTCOLOR);
    wc.hbrBackground = (HBRUSH)(COLOR_BTNFACE + 1);
    wc.lpszClassName = PF_CLASS;
    if (!RegisterClassExW(&wc) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS) return -1;
    g_registered = 1;
    return 0;
}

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

int wpf_open(HWND owner, const kt_bk_form *form, const char *key_state)
{
    RECT rc = { 0, 0, 0, 0 };
    int x, y, w, h;
    if (d.hwnd) { SetForegroundWindow(d.hwnd); return 0; }
    if (register_class() != 0 || !form) return -1;
    memset(&d, 0, sizeof d);
    d.owner = owner;
    d.is_edit = form->orig[0] != '\0';
    d.before = *form;
    d.msg_color = C_INFO;
    d.dpi = wd_dpi_for_window(owner);
    rc.right = px(556);
    rc.bottom = px(540);
    AdjustWindowRectEx(&rc, WS_CAPTION | WS_SYSMENU, FALSE, WS_EX_DLGMODALFRAME);
    w = rc.right - rc.left;
    h = rc.bottom - rc.top;
    place(w, h, &x, &y);
    d.hwnd = CreateWindowExW(WS_EX_DLGMODALFRAME, PF_CLASS, d.is_edit ? L"kiko - Edit provider" : L"kiko - Add provider",
                             WS_CAPTION | WS_SYSMENU | WS_POPUP, x, y, w, h, owner, NULL, g_hinst, NULL);
    if (!d.hwnd) { memset(&d, 0, sizeof d); return -1; }
    d.font = wd_create_message_font(d.dpi);
    d.font_owned = d.font != NULL;
    if (!d.font) d.font = (HFONT)GetStockObject(DEFAULT_GUI_FONT);
    create_fields(key_state);
    add_items(d.kind, KINDS, 4, NULL);
    if (form->kind[0]) {                              /* keep a kind we do not know instead of turning it into "provider" */
        int i, known = 0;
        for (i = 0; i < 4; i++) known |= strcmp(KINDS[i], form->kind) == 0;
        if (!known) {
            const char *one[1];
            snprintf(d.extra_kind, sizeof d.extra_kind, "%s", form->kind);
            one[0] = d.extra_kind;
            add_items(d.kind, one, 1, NULL);
        }
    }
    add_items(d.profile, PROFILES, 4, NULL);
    if (d.cat) {
        int i, n = kt_bk_catalogue_count();
        const char **names = (const char **)calloc((size_t)(n ? n : 1), sizeof *names);
        for (i = 0; names && i < n; i++) names[i] = kt_bk_catalogue_name(i);
        add_items(d.cat, names, names ? n : 0, "(custom: fill in below)");
        free(names);
        SendMessageW(d.cat, CB_SETCURSEL, 0, 0);
    }
    fill(form);
    if (d.is_edit) SendMessageW(d.name, EM_SETREADONLY, TRUE, 0);   /* a rename is refused by kiko */
    sync_enabled();
    EnableWindow(owner, FALSE);
    ShowWindow(d.hwnd, SW_SHOW);
    SetFocus(d.is_edit ? d.url : (d.cat ? d.cat : d.name));
    return 0;
}

void wpf_init(HINSTANCE hinst) { g_hinst = hinst; }
void wpf_set_events(const kt_events *events) { g_events = events; }
int  wpf_is_open(void) { return d.hwnd != NULL; }

int wpf_is_message(MSG *msg)
{
    if (!d.hwnd || !msg->hwnd || (msg->hwnd != d.hwnd && !IsChild(d.hwnd, msg->hwnd))) return 0;
    if (msg->message == WM_KEYDOWN && msg->wParam == VK_ESCAPE && !(d.cat && SendMessageW(d.cat, CB_GETDROPPEDSTATE, 0, 0))
        && !SendMessageW(d.kind, CB_GETDROPPEDSTATE, 0, 0) && !SendMessageW(d.profile, CB_GETDROPPEDSTATE, 0, 0)) {
        wpf_close();
        return 1;
    }
    return IsDialogMessageW(d.hwnd, msg) ? 1 : 0;
}
