/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 *
 * win_providers.c - the "Providers" window (kiko backends): a search box, one table row per backend (Name, Kind,
 * Profile, Address, Key present / missing, Status, Models), a status line, and the buttons Add, Edit, Delete, Test,
 * Start, Stop, Refresh, Close.  Enter / double-click = Edit, Del = Delete, F5 = Test.  Delete asks first; a 409 in_use
 * asks once more ("delete and disable its models").  Add / Edit open win_provform.c.
 *
 * All rules and calls live in the common core (kt_backend_form.c, kt_backend_ops.c, the presenter); this file shows
 * the list it is given and reports clicks through kt_events.  No key value is ever shown or read.  UI thread only.
 */
#include "win_internal.h"

#include <commctrl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "kt_backend_form.h"

#define WP_CLASS L"KikoTrayProviders"

enum { ID_SEARCH = 501, ID_LIST, ID_ADD, ID_EDIT, ID_DELETE, ID_TEST, ID_START, ID_STOP, ID_REFRESH, ID_STATUS,
       ID_LBL_SEARCH, ID_HINT };

#define C_GOOD RGB(0x15, 0x80, 0x3d)
#define C_BAD  RGB(0xb9, 0x1c, 0x1c)
#define C_INFO RGB(0x37, 0x41, 0x51)

typedef struct {
    HWND    hwnd, lbl, search, list, add, edit, del, test, start, stop, refresh, status, hint, close;
    HFONT   font;
    int     font_owned;
    UINT    dpi;
    kt_bk  *rows;                 /* every backend, in kiko's order (the list shows the filtered ones) */
    int     nrows;
    COLORREF status_color;
    char    pending[48];          /* the backend a delete was asked for */
} pw_win;

static HINSTANCE        g_hinst;
static const kt_events *g_events;
static pw_win           w;
static int              g_registered;

static int px(int v) { return MulDiv(v, (int)(w.dpi ? w.dpi : 96), 96); }

static void set_status(const char *text, COLORREF c)
{
    w.status_color = c;
    wu_set_text(w.status, text);
}

/* ---------------------------------------------------------------- the table */

static int sel_row(void)   /* index into w.rows of the selected line, or -1 */
{
    int i = (int)SendMessageW(w.list, LVM_GETNEXTITEM, (WPARAM)-1, LVNI_SELECTED);
    LVITEMW it;
    if (i < 0) return -1;
    memset(&it, 0, sizeof it);
    it.mask = LVIF_PARAM;
    it.iItem = i;
    if (!SendMessageW(w.list, LVM_GETITEMW, 0, (LPARAM)&it)) return -1;
    return (it.lParam >= 0 && it.lParam < w.nrows) ? (int)it.lParam : -1;
}

static const char *selected_name(void)   /* valid until w.rows is replaced */
{
    int r = sel_row();
    return r >= 0 ? w.rows[r].name : "";
}

static void sync_buttons(void)
{
    int r = sel_row();
    EnableWindow(w.edit, r >= 0);
    EnableWindow(w.del, r >= 0);
    EnableWindow(w.test, r >= 0);
    EnableWindow(w.start, r >= 0 && w.rows[r].managed);
    EnableWindow(w.stop, r >= 0 && w.rows[r].managed);
}

/* keep = the name to stay selected ("" = none).  The caller reads it BEFORE w.rows is replaced: the items' lParam are
 * indexes into the old array. */
static void refill(const char *keep)
{
    char *filter = wu_get_text(w.search);
    int i, line = 0, sel_line = -1;
    SendMessageW(w.list, WM_SETREDRAW, FALSE, 0);
    SendMessageW(w.list, LVM_DELETEALLITEMS, 0, 0);
    for (i = 0; i < w.nrows; i++) {
        LVITEMW it;
        int c;
        if (!kt_bk_matches(&w.rows[i], filter)) continue;
        memset(&it, 0, sizeof it);
        it.mask = LVIF_TEXT | LVIF_PARAM;
        it.iItem = line;
        it.lParam = i;
        it.pszText = L"";
        SendMessageW(w.list, LVM_INSERTITEMW, 0, (LPARAM)&it);
        for (c = 0; c < KT_BK_NCOLS; c++) {
            char cell[128];
            wchar_t *ww;
            kt_bk_cell(&w.rows[i], c, cell, sizeof cell);
            ww = kt_win_widen(cell);
            wu_lv_set_textw(w.list, line, c, ww ? ww : L"");
            free(ww);
        }
        if (keep && keep[0] && strcmp(keep, w.rows[i].name) == 0) sel_line = line;
        line++;
    }
    if (sel_line >= 0) {
        LVITEMW it;
        memset(&it, 0, sizeof it);
        it.stateMask = LVIS_SELECTED | LVIS_FOCUSED;
        it.state = LVIS_SELECTED | LVIS_FOCUSED;
        SendMessageW(w.list, LVM_SETITEMSTATE, (WPARAM)sel_line, (LPARAM)&it);
    }
    SendMessageW(w.list, WM_SETREDRAW, TRUE, 0);
    InvalidateRect(w.list, NULL, TRUE);
    free(filter);
    sync_buttons();
}

/* ---------------------------------------------------------------- actions */

static void act_add(void)
{
    kt_bk_form f;
    kt_bk_form_new(&f);
    wpf_open(w.hwnd, &f, "");
}

/* where a missing key has to be put, by the source of its reference */
static const char *missing_hint(const char *ref)
{
    if (strncmp(ref, "env:", 4) == 0) return "missing - set that environment variable before kiko starts";
    if (strncmp(ref, "dotenv:", 7) == 0) return "missing - add it to kiko's .env file";
    if (ref[0] == '/' || strncmp(ref, "keystore:", 9) == 0) return "missing - add it in the Credential Manager";
    return "missing - set the environment variable or add it in the Credential Manager";
}

static void act_edit(void)
{
    int r = sel_row();
    kt_bk_form f;
    char ks[96];
    if (r < 0) return;
    kt_bk_form_from(&w.rows[r], &f);
    if (!w.rows[r].key_ref[0]) snprintf(ks, sizeof ks, "Stored key: none needed");
    else snprintf(ks, sizeof ks, "Stored key: %s", w.rows[r].key_present ? "present" : missing_hint(w.rows[r].key_ref));
    wpf_open(w.hwnd, &f, ks);
}

static int confirm(const wchar_t *text, UINT icon)
{
    return MessageBoxW(w.hwnd, text, L"kiko - Delete provider", MB_YESNO | MB_DEFBUTTON2 | icon) == IDYES;
}

static void act_delete(void)
{
    int r = sel_row();
    wchar_t text[400], *n;
    if (r < 0 || !g_events || !g_events->on_prov_delete) return;
    snprintf(w.pending, sizeof w.pending, "%s", w.rows[r].name);    /* copy: the table may be replaced meanwhile */
    n = kt_win_widen(w.pending);
    _snwprintf(text, 400, L"Delete the provider \"%ls\"?\n\nThis cannot be undone.", n ? n : L"");
    text[399] = L'\0';
    free(n);
    if (!confirm(text, MB_ICONQUESTION) || !IsWindow(w.hwnd) || !g_events) { w.pending[0] = '\0'; return; }
    g_events->on_prov_delete(g_events->ctx, w.pending, 0);
}

static void act_test(void)
{
    int r = sel_row();
    if (r >= 0 && g_events && g_events->on_prov_test) g_events->on_prov_test(g_events->ctx, w.rows[r].name);
}

static void act_start_stop(int start)
{
    int r = sel_row();
    if (r >= 0 && w.rows[r].managed && g_events && g_events->on_prov_action)
        g_events->on_prov_action(g_events->ctx, w.rows[r].name, start);
}

void wp_done(const kt_prov_result *r)
{
    wchar_t text[700], *msg;
    if (!r || !w.hwnd) return;
    if (r->kind == KT_PR_SAVE) { wpf_done(r); }
    if (r->kind == KT_PR_LIST) return;
    set_status(r->message ? r->message : "", (r->ok && (r->kind != KT_PR_TEST || r->test_ok)) ? C_GOOD : C_BAD);
    if (r->kind != KT_PR_DELETE || !w.pending[0] || !r->name || strcmp(r->name, w.pending) != 0) return;
    if (r->ok || !IsWindow(w.hwnd)) { w.pending[0] = '\0'; return; }
    if (r->code && strcmp(r->code, "in_use") == 0) {
        msg = kt_win_widen(r->message ? r->message : "");
        _snwprintf(text, 700, L"%ls.\n\nDelete the provider and disable those models?", msg ? msg : L"");
        text[699] = L'\0';
        free(msg);
        if (confirm(text, MB_ICONWARNING) && IsWindow(w.hwnd) && g_events && g_events->on_prov_delete)
            g_events->on_prov_delete(g_events->ctx, w.pending, 1);
        else
            w.pending[0] = '\0';
    } else {
        w.pending[0] = '\0';                 /* the status line (red) says why */
    }
}

/* ---------------------------------------------------------------- window */

static void layout(void)
{
    RECT rc;
    int m = px(12), gap = px(6), lh = px(22), bh = px(28), bw = px(84), W, y, x, by, sy;
    if (!w.hwnd || !GetClientRect(w.hwnd, &rc)) return;
    W = rc.right - 2 * m;
    y = m;
    MoveWindow(w.lbl, m, y + px(3), px(56), lh, TRUE);
    MoveWindow(w.search, m + px(56), y, px(220), px(24), TRUE);
    MoveWindow(w.hint, m + px(56) + px(232), y + px(3), W - px(56) - px(232), lh, TRUE);
    y += px(24) + gap;
    by = rc.bottom - m - bh;
    sy = by - gap - lh;
    MoveWindow(w.list, m, y, W, sy - gap - y, TRUE);
    MoveWindow(w.status, m, sy, W, lh, TRUE);
    y = by;
    x = m;
    MoveWindow(w.add, x, y, bw, bh, TRUE);      x += bw + gap;
    MoveWindow(w.edit, x, y, bw, bh, TRUE);     x += bw + gap;
    MoveWindow(w.del, x, y, bw, bh, TRUE);      x += bw + gap + px(18);
    MoveWindow(w.test, x, y, bw, bh, TRUE);     x += bw + gap;
    MoveWindow(w.start, x, y, bw, bh, TRUE);    x += bw + gap;
    MoveWindow(w.stop, x, y, bw, bh, TRUE);
    MoveWindow(w.refresh, rc.right - m - 2 * bw - gap, y, bw, bh, TRUE);
    MoveWindow(w.close, rc.right - m - bw, y, bw, bh, TRUE);
    ListView_SetColumnWidth(w.list, 0, px(120));
}

static LRESULT on_notify(NMHDR *h)
{
    if (h->idFrom != ID_LIST) return 0;
    switch (h->code) {
    case LVN_ITEMCHANGED: sync_buttons(); return 0;
    case NM_DBLCLK: act_edit(); return 0;
    case LVN_KEYDOWN: {
        NMLVKEYDOWN *k = (NMLVKEYDOWN *)h;
        if (k->wVKey == VK_DELETE) act_delete();
        else if (k->wVKey == VK_RETURN) act_edit();
        else if (k->wVKey == VK_F5) act_test();
        return 0;
    }
    case NM_CUSTOMDRAW: {
        NMLVCUSTOMDRAW *cd = (NMLVCUSTOMDRAW *)h;
        if (cd->nmcd.dwDrawStage == CDDS_PREPAINT) return CDRF_NOTIFYITEMDRAW;
        if (cd->nmcd.dwDrawStage == CDDS_ITEMPREPAINT) {
            int i = (int)cd->nmcd.lItemlParam;
            if (i >= 0 && i < w.nrows) {
                char st[96];
                kt_bk_cell(&w.rows[i], 5, st, sizeof st);
                if (strncmp(st, "down", 4) == 0 || strncmp(st, "auth_failed", 11) == 0) cd->clrText = C_BAD;
                else if (strcmp(st, "disabled") == 0) cd->clrText = GetSysColor(COLOR_GRAYTEXT);
            }
            return CDRF_NEWFONT;
        }
        return CDRF_DODEFAULT;
    }
    default: return 0;
    }
}

static LRESULT CALLBACK wp_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_SIZE:
        layout();
        return 0;
    case WM_GETMINMAXINFO: {
        MINMAXINFO *mm = (MINMAXINFO *)lp;
        mm->ptMinTrackSize.x = px(760);
        mm->ptMinTrackSize.y = px(380);
        return 0;
    }
    case WM_NOTIFY:
        return on_notify((NMHDR *)lp);
    case WM_CTLCOLORSTATIC:
        if ((HWND)lp == w.status) {
            SetTextColor((HDC)wp, w.status_color);
            SetBkMode((HDC)wp, TRANSPARENT);
            return (LRESULT)GetSysColorBrush(COLOR_BTNFACE);
        }
        break;
    case WM_COMMAND:
        switch (LOWORD(wp)) {
        case ID_SEARCH: if (HIWORD(wp) == EN_CHANGE) refill(selected_name()); return 0;
        case ID_ADD: if (HIWORD(wp) == BN_CLICKED) act_add(); return 0;
        case ID_EDIT: if (HIWORD(wp) == BN_CLICKED) act_edit(); return 0;
        case ID_DELETE: if (HIWORD(wp) == BN_CLICKED) act_delete(); return 0;
        case ID_TEST: if (HIWORD(wp) == BN_CLICKED) act_test(); return 0;
        case ID_START: if (HIWORD(wp) == BN_CLICKED) act_start_stop(1); return 0;
        case ID_STOP: if (HIWORD(wp) == BN_CLICKED) act_start_stop(0); return 0;
        case ID_REFRESH:
            if (HIWORD(wp) == BN_CLICKED && g_events && g_events->on_prov_refresh) g_events->on_prov_refresh(g_events->ctx);
            return 0;
        case IDCANCEL: DestroyWindow(hwnd); return 0;      /* Close button and Esc */
        default: return 0;
        }
    case WM_CLOSE:
        DestroyWindow(hwnd);
        return 0;
    case WM_DESTROY:
        wpf_close();
        if (g_events && g_events->on_prov_closed) g_events->on_prov_closed(g_events->ctx);
        if (w.font && w.font_owned) DeleteObject(w.font);
        free(w.rows);
        memset(&w, 0, sizeof w);   /* a late answer finds no window and is dropped */
        return 0;
    default:
        break;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

static HWND child(const wchar_t *cls, const wchar_t *text, DWORD style, DWORD ex, int id)
{
    return CreateWindowExW(ex, cls, text, WS_CHILD | WS_VISIBLE | style, 0, 0, 10, 10, w.hwnd, (HMENU)(UINT_PTR)id,
                           g_hinst, NULL);
}

static int create_window(void)
{
    HWND all[14];
    int i;
    static const wchar_t *const heads[KT_BK_NCOLS] = { L"Name", L"Kind", L"Profile", L"Address", L"Key", L"Status", L"Models" };
    static const int widths[KT_BK_NCOLS] = { 120, 100, 90, 230, 90, 170, 60 };
    if (!g_registered) {
        WNDCLASSEXW wc;
        memset(&wc, 0, sizeof wc);
        wc.cbSize = sizeof wc;
        wc.lpfnWndProc = wp_proc;
        wc.hInstance = g_hinst;
        wc.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_ARROW);
        wc.hIcon = (HICON)LoadImageW(g_hinst, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXICON),
                                     GetSystemMetrics(SM_CYICON), LR_DEFAULTCOLOR);
        wc.hIconSm = (HICON)LoadImageW(g_hinst, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXSMICON),
                                       GetSystemMetrics(SM_CYSMICON), LR_DEFAULTCOLOR);
        wc.hbrBackground = (HBRUSH)(COLOR_BTNFACE + 1);
        wc.lpszClassName = WP_CLASS;
        if (!RegisterClassExW(&wc) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS) return -1;
        g_registered = 1;
    }
    memset(&w, 0, sizeof w);
    w.dpi = wd_dpi_for_window(NULL);
    w.status_color = C_INFO;
    w.hwnd = CreateWindowExW(0, WP_CLASS, L"kiko - Providers", WS_OVERLAPPEDWINDOW, CW_USEDEFAULT, CW_USEDEFAULT,
                             px(900), px(500), NULL, NULL, g_hinst, NULL);
    if (!w.hwnd) return -1;
    w.dpi = wd_dpi_for_window(w.hwnd);
    w.font = wd_create_message_font(w.dpi);
    w.font_owned = w.font != NULL;
    if (!w.font) w.font = (HFONT)GetStockObject(DEFAULT_GUI_FONT);
    w.lbl = child(L"STATIC", L"Search", SS_LEFT, 0, ID_LBL_SEARCH);
    w.search = child(L"EDIT", L"", WS_TABSTOP | WS_BORDER | ES_AUTOHSCROLL, 0, ID_SEARCH);
    w.hint = child(L"STATIC", L"Enter = Edit   Del = Delete   F5 = Test   !c = may log or train on data", SS_LEFT | SS_NOPREFIX,
                   0, ID_HINT);
    w.list = child(WC_LISTVIEWW, L"", WS_TABSTOP | WS_BORDER | LVS_REPORT | LVS_SINGLESEL | LVS_SHOWSELALWAYS, 0, ID_LIST);
    w.status = child(L"STATIC", L"", SS_LEFT | SS_NOPREFIX | SS_ENDELLIPSIS, 0, ID_STATUS);
    w.add = child(L"BUTTON", L"Add...", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_ADD);
    w.edit = child(L"BUTTON", L"Edit...", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_EDIT);
    w.del = child(L"BUTTON", L"Delete...", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_DELETE);
    w.test = child(L"BUTTON", L"Test", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_TEST);
    w.start = child(L"BUTTON", L"Start", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_START);
    w.stop = child(L"BUTTON", L"Stop", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_STOP);
    w.refresh = child(L"BUTTON", L"Refresh", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_REFRESH);
    w.close = child(L"BUTTON", L"Close", WS_TABSTOP | BS_PUSHBUTTON, 0, IDCANCEL);
    all[0] = w.lbl; all[1] = w.search; all[2] = w.hint; all[3] = w.list; all[4] = w.status; all[5] = w.add;
    all[6] = w.edit; all[7] = w.del; all[8] = w.test; all[9] = w.start; all[10] = w.stop; all[11] = w.refresh;
    all[12] = w.close; all[13] = NULL;
    for (i = 0; i < 13; i++) {
        if (!all[i]) { DestroyWindow(w.hwnd); return -1; }
        SendMessageW(all[i], WM_SETFONT, (WPARAM)w.font, TRUE);
    }
    SendMessageW(w.list, LVM_SETEXTENDEDLISTVIEWSTYLE, LVS_EX_FULLROWSELECT | LVS_EX_DOUBLEBUFFER,
                 LVS_EX_FULLROWSELECT | LVS_EX_DOUBLEBUFFER);
    for (i = 0; i < KT_BK_NCOLS; i++) wu_lv_add_column(w.list, i, heads[i], px(widths[i]));
    SendMessageW(w.search, EM_SETLIMITTEXT, 60, 0);
    sync_buttons();
    layout();
    return 0;
}

/* ---------------------------------------------------------------- public API (win_internal.h) */

void wp_init(HINSTANCE hinst) { g_hinst = hinst; wpf_init(hinst); }

void wp_set_events(const kt_events *events)
{
    g_events = events;
    wpf_set_events(events);
}

void wp_show(const kt_bklist *list, const char *status, int focus)
{
    int i, n = kt_bk_list_count(list);
    kt_bk *rows;
    char keep[48] = "";
    if (!w.hwnd && create_window() != 0) return;
    snprintf(keep, sizeof keep, "%s", selected_name());
    rows = (kt_bk *)calloc((size_t)(n ? n : 1), sizeof *rows);
    if (rows) {
        for (i = 0; i < n; i++) rows[i] = *kt_bk_list_get(list, i);
        free(w.rows);
        w.rows = rows;
        w.nrows = n;
        refill(keep);
    }
    if (status && status[0]) set_status(status, C_INFO);   /* wp_done colours a failure right after */
    if (focus) {
        if (IsIconic(w.hwnd)) ShowWindow(w.hwnd, SW_RESTORE);
        else ShowWindow(w.hwnd, SW_SHOW);
        SetForegroundWindow(w.hwnd);    /* opened from the tray menu by the user */
    } else if (!IsWindowVisible(w.hwnd)) {
        ShowWindow(w.hwnd, SW_SHOWNA);
    }
}

void wp_close(void)
{
    if (w.hwnd) DestroyWindow(w.hwnd);
}

int wp_is_message(MSG *msg)
{
    if (wpf_is_message(msg)) return 1;       /* the Add / Edit dialog first: it is modal over this window */
    /* Enter on the list = Edit.  IsDialogMessage would turn it into IDOK (ignored here), so catch it first. */
    if (w.hwnd && msg->message == WM_KEYDOWN && msg->wParam == VK_RETURN && msg->hwnd == w.list) {
        act_edit();
        return 1;
    }
    if (w.hwnd && msg->hwnd && (msg->hwnd == w.hwnd || IsChild(w.hwnd, msg->hwnd)))
        return IsDialogMessageW(w.hwnd, msg) ? 1 : 0;
    return 0;
}
