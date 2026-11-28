/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5, claude-opus-5-5
 *
 * win_edit.c - the native "Edit models" window.  A report-mode ListView (LVS_EX_CHECKBOXES: the check box of a row is
 * its Enabled flag) with the columns Enabled, Name, Roles, Key, Status, Last check, Ping, Context, Max out.
 *
 * Roles and Key are plain text cells.  The first click on one (or Enter on the selected row) only focuses it: it turns
 * yellow with a 2px border, as in the tk tray.  A second click, Enter, F2 or F4 opens ONE editor for that cell:
 *   - Roles: a popup with a check box per class.  Ticks stay in the popup until it closes: Enter or a click outside
 *     commits them, Esc closes without change.  The last role cannot be unticked.
 *   - Key: an edit field over the cell with the key REFERENCE (keystore:NAME, env:NAME, dotenv:NAME or NAME - never
 *     a key value).  Enter or a click outside commits (POST .../key_ref), Esc cancels.
 * Left / Right move the focus between Roles and Key; Esc drops it.  Only one editor exists at a time; it is created
 * when it opens and destroyed when it closes.
 *
 * The Key cell shows a key glyph (green = key present, red = missing, grey = no key set) and the reference.  Ping
 * (a drawn button per row) and "Ping all" run POST .../ping on the presenter's worker; the row shows "pinging..."
 * until the answer.  The status reason ("not checked yet - press Ping", "last check 12:00 failed: ...") is the row's
 * tooltip and the line under the table for the selected row.
 *
 * All rules (at least one role, primary, dirty state, save, key reference check) live in the common core
 * (kt_edit.c); this file only renders what the kt_edit getters return and reports the user's actions through
 * kt_events.  UI thread only.
 */
#include "win_internal.h"

#include <commctrl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#include "kt_edit.h"
#include "kt_util.h"

#ifndef LVN_BEGINSCROLL
#define LVN_BEGINSCROLL (LVN_FIRST - 80)
#endif

#define EDIT_CLASS  L"KikoTrayEditModels"
#define POP_CLASS   L"KikoTrayRolesPopup"

#define ID_LIST     301
#define ID_STATUS   302
#define ID_INFO     303
#define ID_KEYEDIT  304
#define ID_SAVE     310
#define ID_CANCEL   311
#define ID_REFRESH  312
#define ID_PINGALL  313

#define FOCUS_BG    RGB(0xfd, 0xe0, 0x47)   /* the tk tray's focused field: yellow */
#define FOCUS_RING  RGB(0x1f, 0x29, 0x37)   /* its 2px border */
#define KEY_OK      RGB(0x15, 0x80, 0x3d)
#define KEY_MISSING RGB(0xb9, 0x1c, 0x1c)
#define KEY_NONE    RGB(0x9c, 0xa3, 0xaf)
#define TEXT_BAD    RGB(0xb9, 0x1c, 0x1c)

enum { COL_ENABLED = 0, COL_NAME, COL_ROLES, COL_KEY, COL_STATUS, COL_LAST, COL_PING, COL_CONTEXT, COL_MAXOUT, COL_COUNT };

typedef struct {
    wchar_t *roles, *key, *last, *reason, *status, *name_w;
    char    *name;         /* UTF-8 */
    char    *key_ref;      /* UTF-8, "" when none */
    int      key_state;    /* KT_KEY_* */
    int      pinging;
    int      ping_failed;
    int      primary;      /* primary class index, -1 none */
} row_snap;

typedef struct {
    HWND   hwnd, list, status, info, save, cancel, refresh, pingall;
    HFONT  font;
    int    font_owned;
    UINT   dpi;
    /* snapshot of the last show (the kt_edit pointer is only valid during the call) */
    int    ncls;
    wchar_t **cls;
    int    nrows;
    unsigned char *has;       /* nrows * ncls: class ticked in the row */
    row_snap *rows;
    int    busy;
    int    sync;              /* > 0 while we change the controls ourselves (no events) */
    /* the focused cell (yellow): COL_ROLES / COL_KEY, -1 = none */
    int    frow, fcol;
    /* the roles popup (one editor at a time: the popup or the key field) */
    HWND   pop, pop_list;
    int    pop_row;
    char   pop_model[160];    /* the model the editor was opened for: a reload that moves the rows closes it */
    unsigned char *pop_sel;   /* ncls flags: the ticks in the popup, sent on commit */
    int    pop_ncls;
    DWORD  pop_closed_at;     /* GetTickCount() of the last close, and its row: a click that closed it must not reopen it */
    int    pop_closed_row;
    /* the key reference field */
    HWND   kedit;
    int    kedit_row;
    char   kedit_model[160];
} edit_win;

static HINSTANCE        g_hinst;
static const kt_events *g_events;
static edit_win         g;
static int              g_class_registered;

static int px(int v) { return MulDiv(v, (int)(g.dpi ? g.dpi : 96), 96); }

static void update_info(void);
static void kedit_close(int commit);

/* ---------------------------------------------------------------- snapshot */

static void snapshot_free(void)
{
    int i;
    for (i = 0; g.cls && i < g.ncls; i++) free(g.cls[i]);      /* the arrays may be NULL after a failed take */
    free(g.cls);
    for (i = 0; g.rows && i < g.nrows; i++) {
        row_snap *r = &g.rows[i];
        free(r->roles); free(r->key); free(r->last); free(r->reason); free(r->status); free(r->name_w);
        free(r->name); free(r->key_ref);
    }
    free(g.rows);
    free(g.has);
    g.cls = NULL; g.rows = NULL; g.has = NULL;
    g.ncls = g.nrows = 0;
}

static void snapshot_take(const kt_edit *e)
{
    int r, c;
    snapshot_free();
    g.ncls = kt_edit_nclasses(e);
    g.nrows = kt_edit_nmodels(e);
    g.cls = (wchar_t **)calloc((size_t)(g.ncls ? g.ncls : 1), sizeof *g.cls);
    g.rows = (row_snap *)calloc((size_t)(g.nrows ? g.nrows : 1), sizeof *g.rows);
    g.has = (unsigned char *)calloc((size_t)(g.ncls * g.nrows ? g.ncls * g.nrows : 1), 1);
    if (!g.cls || !g.rows || !g.has) { snapshot_free(); return; }
    for (c = 0; c < g.ncls; c++) g.cls[c] = kt_win_widen(kt_edit_class_name(e, c));
    for (r = 0; r < g.nrows; r++) {
        row_snap *s = &g.rows[r];
        char buf[400];
        s->roles = kt_win_widen(kt_edit_roles_text(e, r));
        s->key = kt_win_widen(kt_edit_key_text(e, r));
        kt_edit_last_check(e, r, buf, sizeof buf);
        s->last = kt_win_widen(buf);
        kt_edit_status_reason(e, r, buf, sizeof buf);
        s->reason = kt_win_widen(buf);
        s->status = kt_win_widen(kt_edit_model_status(e, r));
        s->name_w = kt_win_widen(kt_edit_model_name(e, r));
        s->name = kt_strdup(kt_edit_model_name(e, r));
        s->key_ref = kt_strdup(kt_edit_key_ref(e, r));
        s->key_state = kt_edit_key_state(e, r);
        s->pinging = kt_edit_pinging(e, r);
        s->ping_failed = !s->pinging && strstr(buf, " failed: ") != NULL;
        s->primary = -1;
        for (c = 0; c < g.ncls; c++) {
            g.has[r * g.ncls + c] = (unsigned char)(kt_edit_has_role(e, r, c) ? 1 : 0);
            if (kt_edit_is_primary(e, r, c)) s->primary = c;
        }
    }
}

static const row_snap *snap(int row) { return (g.rows && row >= 0 && row < g.nrows) ? &g.rows[row] : NULL; }

static const char *row_name(int row)
{
    const row_snap *s = snap(row);
    return (s && s->name) ? s->name : "";
}

/* ---------------------------------------------------------------- list helpers */

static void lv_set_text(HWND lv, int item, int sub, const char *utf8)
{
    LVITEMW it;
    wchar_t *w = kt_win_widen(utf8 ? utf8 : "");
    memset(&it, 0, sizeof it);
    it.iSubItem = sub;
    it.pszText = w ? w : (wchar_t *)L"";
    SendMessageW(lv, LVM_SETITEMTEXTW, (WPARAM)item, (LPARAM)&it);
    free(w);
}

static void lv_set_check(HWND lv, int item, int on)
{
    LVITEMW it;
    memset(&it, 0, sizeof it);
    it.stateMask = LVIS_STATEIMAGEMASK;
    it.state = INDEXTOSTATEIMAGEMASK(on ? 2 : 1);
    SendMessageW(lv, LVM_SETITEMSTATE, (WPARAM)item, (LPARAM)&it);
}

static int lv_get_check(HWND lv, int item)
{
    UINT st = (UINT)SendMessageW(lv, LVM_GETITEMSTATE, (WPARAM)item, LVIS_STATEIMAGEMASK);
    return ((st & LVIS_STATEIMAGEMASK) >> 12) == 2;
}

static void lv_add_column(HWND lv, int idx, const wchar_t *name, int width)
{
    LVCOLUMNW col;
    memset(&col, 0, sizeof col);
    col.mask = LVCF_TEXT | LVCF_WIDTH | LVCF_FMT | LVCF_SUBITEM;
    col.fmt = LVCFMT_LEFT;
    col.cx = width;
    col.pszText = (wchar_t *)name;
    col.iSubItem = idx;
    SendMessageW(lv, LVM_INSERTCOLUMNW, (WPARAM)idx, (LPARAM)&col);
}

static int cell_rect(int row, int col, RECT *rc)
{
    memset(rc, 0, sizeof *rc);
    rc->top = col;
    rc->left = LVIR_BOUNDS;
    return (int)SendMessageW(g.list, LVM_GETSUBITEMRECT, (WPARAM)row, (LPARAM)rc);
}

static int selected_row(void) { return (int)SendMessageW(g.list, LVM_GETNEXTITEM, (WPARAM)-1, LVNI_SELECTED); }

static void invalidate_cell(int row, int col)
{
    RECT rc;
    if (row >= 0 && col >= 0 && cell_rect(row, col, &rc)) InvalidateRect(g.list, &rc, TRUE);
}

static void set_focus_cell(int row, int col)
{
    if (row == g.frow && col == g.fcol) return;
    invalidate_cell(g.frow, g.fcol);
    g.frow = col >= 0 ? row : -1;
    g.fcol = row >= 0 ? col : -1;
    invalidate_cell(g.frow, g.fcol);
}

/* ---------------------------------------------------------------- the roles popup */

/* commit = 1: send the ticks that differ from the row (ticks first, then unticks: the last-role rule never trips);
 * 0: drop them (Esc, a reload that moved the row, the window closing). */
static void pop_close(int commit)
{
    HWND h = g.pop;
    int row = g.pop_row, c, n = 0, k;
    int ncls = g.pop_ncls;
    int *ids = NULL, *ons = NULL;

    if (!h) return;
    g.pop_closed_at = GetTickCount();
    g.pop_closed_row = row;
    g.pop = NULL;        /* first: WM_ACTIVATE / WM_DESTROY re-enter */
    g.pop_list = NULL;
    if (commit && g.pop_sel && row >= 0 && row < g.nrows && ncls == g.ncls && g.has
        && strcmp(row_name(row), g.pop_model) == 0) {
        ids = (int *)calloc((size_t)(ncls ? ncls : 1), sizeof *ids);
        ons = (int *)calloc((size_t)(ncls ? ncls : 1), sizeof *ons);
        if (ids && ons) {
            for (k = 1; k >= 0; k--)          /* pass 1: ticks, pass 0: unticks */
                for (c = 0; c < ncls; c++)
                    if (g.pop_sel[c] == k && g.has[row * ncls + c] != k) { ids[n] = c; ons[n] = k; n++; }
        }
    }
    free(g.pop_sel);
    g.pop_sel = NULL;
    DestroyWindow(h);
    /* the events re-show the window (and replace the snapshot), so the list of changes was copied first */
    for (k = 0; k < n; k++)
        if (g_events && g_events->on_edit_role) g_events->on_edit_role(g_events->ctx, row, ids[k], ons[k]);
    free(ids);
    free(ons);
}

static void pop_fill(void)
{
    int c;
    if (!g.pop_list || !g.pop_sel || g.pop_row < 0 || g.pop_row >= g.nrows) return;
    g.sync++;
    for (c = 0; c < g.pop_ncls && c < g.ncls; c++) {
        wchar_t label[96];
        LVITEMW it;
        if (g.rows[g.pop_row].primary == c) _snwprintf(label, 96, L"%ls  (primary)", g.cls[c] ? g.cls[c] : L"");
        else _snwprintf(label, 96, L"%ls", g.cls[c] ? g.cls[c] : L"");
        label[95] = L'\0';
        if ((int)SendMessageW(g.pop_list, LVM_GETITEMCOUNT, 0, 0) <= c) {
            memset(&it, 0, sizeof it);
            it.mask = LVIF_TEXT;
            it.iItem = c;
            it.pszText = label;
            SendMessageW(g.pop_list, LVM_INSERTITEMW, 0, (LPARAM)&it);
        } else {
            memset(&it, 0, sizeof it);
            it.pszText = label;
            SendMessageW(g.pop_list, LVM_SETITEMTEXTW, (WPARAM)c, (LPARAM)&it);
        }
        lv_set_check(g.pop_list, c, g.pop_sel[c]);
    }
    g.sync--;
}

static void pop_item_toggled(int cls, int on)
{
    int c, n = 0;
    if (g.sync || !g.pop_sel || cls < 0 || cls >= g.pop_ncls) return;
    for (c = 0; c < g.pop_ncls; c++) n += g.pop_sel[c] ? 1 : 0;
    if (!on && g.pop_sel[cls] && n <= 1) {           /* a model keeps at least one role: put the tick back */
        wchar_t msg[200];
        wchar_t *name = kt_win_widen(g.pop_model);
        g.sync++;
        lv_set_check(g.pop_list, cls, 1);
        g.sync--;
        _snwprintf(msg, 200, L"%ls keeps at least one role", name ? name : L"the model");
        msg[199] = L'\0';
        free(name);
        SetWindowTextW(g.info, msg);
        MessageBeep(MB_OK);
        return;
    }
    g.pop_sel[cls] = (unsigned char)(on ? 1 : 0);
}

static LRESULT CALLBACK pop_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_ACTIVATE:
        if (LOWORD(wp) == WA_INACTIVE && hwnd == g.pop) pop_close(1);   /* a click outside commits */
        return 0;
    case WM_SIZE:
        if (g.pop_list) {
            RECT rc;
            GetClientRect(hwnd, &rc);
            MoveWindow(g.pop_list, 0, 0, rc.right, rc.bottom, TRUE);
            SendMessageW(g.pop_list, LVM_SETCOLUMNWIDTH, 0, (LPARAM)(rc.right > 20 ? rc.right - 4 : 16));
        }
        return 0;
    case WM_NOTIFY: {
        const NMHDR *h = (const NMHDR *)lp;
        if (!g.pop_list || h->hwndFrom != g.pop_list) break;
        if (h->code == LVN_ITEMCHANGED) {
            const NMLISTVIEW *nm = (const NMLISTVIEW *)lp;
            if ((nm->uChanged & LVIF_STATE) && nm->iItem >= 0
                && ((nm->uNewState ^ nm->uOldState) & LVIS_STATEIMAGEMASK) && (nm->uOldState & LVIS_STATEIMAGEMASK)) {
                int on = ((nm->uNewState & LVIS_STATEIMAGEMASK) >> 12) == 2;
                pop_item_toggled(nm->iItem, on);
            }
            return 0;
        }
        if (h->code == NM_CLICK) {            /* a click on the text toggles too (not only on the box) */
            const NMITEMACTIVATE *ia = (const NMITEMACTIVATE *)lp;
            LVHITTESTINFO ht;
            memset(&ht, 0, sizeof ht);
            ht.pt = ia->ptAction;
            if (SendMessageW(g.pop_list, LVM_HITTEST, 0, (LPARAM)&ht) >= 0 && (ht.flags & LVHT_ONITEMLABEL))
                lv_set_check(g.pop_list, ht.iItem, !lv_get_check(g.pop_list, ht.iItem));
            return 0;
        }
        if (h->code == LVN_KEYDOWN) {
            const NMLVKEYDOWN *kd = (const NMLVKEYDOWN *)lp;
            if (kd->wVKey == VK_ESCAPE || kd->wVKey == VK_RETURN) {
                pop_close(kd->wVKey == VK_RETURN);
                if (g.list) SetFocus(g.list);
            }
            return 0;
        }
        break;
    }
    case WM_CLOSE:
        pop_close(0);
        return 0;
    default:
        break;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

static void pop_open(int row)
{
    RECT cell, work;
    POINT pt;
    HMONITOR mon;
    MONITORINFO mi;
    int w, h, rows, c;

    pop_close(1);
    kedit_close(1);
    if (row < 0 || row >= g.nrows || g.ncls <= 0 || g.busy || !g.has) return;
    if (!cell_rect(row, COL_ROLES, &cell)) return;
    pt.x = cell.left;
    pt.y = cell.bottom;
    ClientToScreen(g.list, &pt);
    rows = g.ncls > 10 ? 10 : g.ncls;
    w = cell.right - cell.left;
    if (w < px(200)) w = px(200);
    h = rows * px(24) + px(6);
    /* keep it inside the work area of the monitor the cell is on; above the cell when there is no room below */
    mon = MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST);
    memset(&mi, 0, sizeof mi);
    mi.cbSize = sizeof mi;
    if (mon && GetMonitorInfoW(mon, &mi)) {
        work = mi.rcWork;
        if (pt.y + h > work.bottom) pt.y = pt.y - (cell.bottom - cell.top) - h;
        if (pt.y < work.top) pt.y = work.top;
        if (pt.x + w > work.right) pt.x = work.right - w;
        if (pt.x < work.left) pt.x = work.left;
    }

    g.pop_sel = (unsigned char *)calloc((size_t)g.ncls, 1);
    if (!g.pop_sel) return;
    for (c = 0; c < g.ncls; c++) g.pop_sel[c] = g.has[row * g.ncls + c];
    g.pop_ncls = g.ncls;
    g.pop_row = row;
    snprintf(g.pop_model, sizeof g.pop_model, "%s", row_name(row));
    g.pop = CreateWindowExW(WS_EX_TOOLWINDOW, POP_CLASS, L"", WS_POPUP | WS_BORDER, pt.x, pt.y, w, h, g.hwnd, NULL,
                            g_hinst, NULL);
    if (!g.pop) { free(g.pop_sel); g.pop_sel = NULL; return; }
    g.pop_list = CreateWindowExW(0, WC_LISTVIEWW, L"", WS_CHILD | WS_VISIBLE | LVS_REPORT | LVS_NOCOLUMNHEADER | LVS_SINGLESEL
                                 | LVS_SHOWSELALWAYS, 0, 0, w, h, g.pop, (HMENU)(UINT_PTR)ID_LIST, g_hinst, NULL);
    if (!g.pop_list) { pop_close(0); return; }
    SendMessageW(g.pop_list, LVM_SETEXTENDEDLISTVIEWSTYLE, LVS_EX_CHECKBOXES | LVS_EX_FULLROWSELECT,
                 LVS_EX_CHECKBOXES | LVS_EX_FULLROWSELECT);
    SendMessageW(g.pop_list, WM_SETFONT, (WPARAM)g.font, TRUE);
    lv_add_column(g.pop_list, 0, L"", w - 4);
    pop_fill();
    ShowWindow(g.pop, SW_SHOW);
    SetFocus(g.pop_list);
    {
        LVITEMW first;
        memset(&first, 0, sizeof first);
        first.stateMask = LVIS_FOCUSED | LVIS_SELECTED;
        first.state = LVIS_FOCUSED | LVIS_SELECTED;
        SendMessageW(g.pop_list, LVM_SETITEMSTATE, 0, (LPARAM)&first);
    }
}

/* ---------------------------------------------------------------- the key reference field */

static void kedit_close(int commit)
{
    HWND h = g.kedit;
    int row = g.kedit_row, len;
    char *text = NULL;
    if (!h) return;
    g.kedit = NULL;      /* first: WM_KILLFOCUS re-enters while the field is destroyed */
    if (commit) {
        wchar_t *w;
        len = GetWindowTextLengthW(h);
        w = (wchar_t *)calloc((size_t)len + 1, sizeof *w);
        if (w) {
            GetWindowTextW(h, w, len + 1);
            text = kt_win_narrow(w);
            free(w);
        }
    }
    DestroyWindow(h);
    update_info();
    if (commit && text && row >= 0 && row < g.nrows && strcmp(row_name(row), g.kedit_model) == 0
        && strcmp(text, g.rows[row].key_ref ? g.rows[row].key_ref : "") != 0
        && g_events && g_events->on_edit_key_ref)
        g_events->on_edit_key_ref(g_events->ctx, row, text);
    free(text);
}

static LRESULT CALLBACK kedit_subclass(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp, UINT_PTR id, DWORD_PTR data)
{
    (void)data;
    switch (msg) {
    case WM_GETDLGCODE:
        return DLGC_WANTALLKEYS | DefSubclassProc(hwnd, msg, wp, lp);
    case WM_KEYDOWN:
        if (wp == VK_RETURN || wp == VK_ESCAPE) {
            int commit = wp == VK_RETURN;
            HWND list = g.list;
            kedit_close(commit);
            if (list) SetFocus(list);
            return 0;
        }
        break;
    case WM_CHAR:
        if (wp == '\r' || wp == 27) return 0;   /* no beep for the keys handled above */
        break;
    case WM_KILLFOCUS:
        if (hwnd == g.kedit) kedit_close(1);    /* a click outside commits */
        break;
    case WM_NCDESTROY:
        RemoveWindowSubclass(hwnd, kedit_subclass, id);
        break;
    default:
        break;
    }
    return DefSubclassProc(hwnd, msg, wp, lp);
}

static void kedit_open(int row)
{
    RECT cell;
    wchar_t *w;
    pop_close(1);
    kedit_close(1);
    if (row < 0 || row >= g.nrows || g.busy || !cell_rect(row, COL_KEY, &cell)) return;
    g.kedit_row = row;
    snprintf(g.kedit_model, sizeof g.kedit_model, "%s", row_name(row));
    g.kedit = CreateWindowExW(0, L"EDIT", L"", WS_CHILD | WS_VISIBLE | WS_BORDER | ES_AUTOHSCROLL, cell.left, cell.top,
                              cell.right - cell.left, cell.bottom - cell.top, g.list, (HMENU)(UINT_PTR)ID_KEYEDIT,
                              g_hinst, NULL);
    if (!g.kedit) return;
    SendMessageW(g.kedit, WM_SETFONT, (WPARAM)g.font, TRUE);
    SendMessageW(g.kedit, EM_SETLIMITTEXT, 80, 0);
    SetWindowSubclass(g.kedit, kedit_subclass, 1, 0);
    w = kt_win_widen(g.rows[row].key_ref ? g.rows[row].key_ref : "");
    SetWindowTextW(g.kedit, w ? w : L"");
    free(w);
    SendMessageW(g.kedit, EM_SETSEL, 0, -1);
    SetWindowTextW(g.info, L"Key reference: keystore:NAME, env:NAME, dotenv:NAME or NAME - the NAME of the key, never "
                           L"the key itself.  Enter saves, Esc cancels.");
    SetFocus(g.kedit);
}

static void activate_cell(int row, int col)
{
    if (row < 0 || g.busy) return;
    set_focus_cell(row, col);
    if (col == COL_ROLES) pop_open(row);
    else if (col == COL_KEY) kedit_open(row);
}

/* ---------------------------------------------------------------- main window */

static void layout(void)
{
    RECT rc;
    int m = px(12), gap = px(8), bh = px(30), bw = px(130), sh = px(24), y, yi;
    if (!g.hwnd || !g.list || !GetClientRect(g.hwnd, &rc)) return;
    MoveWindow(g.status, m, m, rc.right - 2 * m, sh, TRUE);
    y = rc.bottom - m - bh;
    yi = y - gap - sh;
    MoveWindow(g.list, m, m + sh + gap, rc.right - 2 * m, yi - gap - (m + sh + gap), TRUE);
    MoveWindow(g.info, m, yi, rc.right - 2 * m, sh, TRUE);
    MoveWindow(g.save, m, y, bw, bh, TRUE);
    MoveWindow(g.cancel, m + bw + gap, y, bw - px(30), bh, TRUE);
    MoveWindow(g.refresh, m + 2 * bw + gap * 2 - px(30), y, bw - px(30), bh, TRUE);
    MoveWindow(g.pingall, m + 3 * bw + gap * 3 - px(60), y, bw - px(30), bh, TRUE);
    if (g.kedit) kedit_close(1);   /* the cell moved */
}

static HFONT message_font(UINT dpi, int *owned)
{
    HFONT f = wd_create_message_font(dpi);
    *owned = f != NULL;
    return f ? f : (HFONT)GetStockObject(DEFAULT_GUI_FONT);
}

static void apply_font(void)
{
    HWND all[7];
    int i;
    all[0] = g.list; all[1] = g.status; all[2] = g.save; all[3] = g.cancel; all[4] = g.refresh; all[5] = g.info;
    all[6] = g.pingall;
    for (i = 0; i < 7; i++)
        if (all[i]) SendMessageW(all[i], WM_SETFONT, (WPARAM)g.font, TRUE);
}

static const wchar_t *key_word(int state)
{
    return state == KT_KEY_PRESENT ? L" (key present)" : state == KT_KEY_MISSING ? L" (no key found under it)" : L"";
}

static void update_info(void)
{
    int row;
    const row_snap *s;
    wchar_t buf[600];
    if (!g.info || !g.list || g.kedit) return;
    row = selected_row();
    s = snap(row);
    if (!s) {
        SetWindowTextW(g.info, L"Click a Roles or Key cell to select it, click again (or Enter) to edit it.  "
                               L"Ping checks a model.");
        return;
    }
    _snwprintf(buf, 600, L"%ls: status %ls - %ls.   Key: %ls%ls", s->name_w ? s->name_w : L"",
               (s->status && s->status[0]) ? s->status : L"?", s->reason ? s->reason : L"", s->key ? s->key : L"",
               key_word(s->key_state));
    buf[599] = L'\0';
    SetWindowTextW(g.info, buf);
}

static int row_selected(int row)
{
    return ((UINT)SendMessageW(g.list, LVM_GETITEMSTATE, (WPARAM)row, LVIS_SELECTED) & LVIS_SELECTED) != 0;
}

/* background + text colour of a custom-drawn cell, as the list would draw it */
static void cell_colors(int row, int focused, COLORREF *bg, COLORREF *fg)
{
    if (focused) { *bg = FOCUS_BG; *fg = RGB(0, 0, 0); return; }
    if (row_selected(row)) {
        int active = GetFocus() == g.list;
        *bg = GetSysColor(active ? COLOR_HIGHLIGHT : COLOR_BTNFACE);
        *fg = GetSysColor(active ? COLOR_HIGHLIGHTTEXT : COLOR_WINDOWTEXT);
        return;
    }
    *bg = GetSysColor(g.busy ? COLOR_BTNFACE : COLOR_WINDOW);
    *fg = GetSysColor(g.busy ? COLOR_GRAYTEXT : COLOR_WINDOWTEXT);
}

static void fill(HDC dc, const RECT *rc, COLORREF c)
{
    HBRUSH b = CreateSolidBrush(c);
    if (b) { FillRect(dc, rc, b); DeleteObject(b); }
}

static void focus_ring(HDC dc, const RECT *rc)
{
    HBRUSH b = CreateSolidBrush(FOCUS_RING);
    RECT r = *rc;
    int i, t = px(2) < 2 ? 2 : px(2);
    if (!b) return;
    for (i = 0; i < t; i++) {
        FrameRect(dc, &r, b);
        InflateRect(&r, -1, -1);
    }
    DeleteObject(b);
}

/* a small key: a ring on the left, a shaft to the right, two teeth down */
static void draw_key(HDC dc, int x, int cy, int size, COLORREF color)
{
    int w = px(2) < 2 ? 2 : px(2), d = size / 2, x1 = x + d, x2 = x + size;
    HPEN pen = CreatePen(PS_SOLID, w, color);
    HGDIOBJ op, ob;
    if (!pen) return;
    op = SelectObject(dc, pen);
    ob = SelectObject(dc, GetStockObject(NULL_BRUSH));
    Ellipse(dc, x, cy - d / 2 - 1, x + d, cy + d / 2 + 1);
    MoveToEx(dc, x1, cy, NULL);
    LineTo(dc, x2, cy);
    MoveToEx(dc, x2 - w / 2, cy, NULL);
    LineTo(dc, x2 - w / 2, cy + d / 2);
    MoveToEx(dc, x2 - size / 4, cy, NULL);
    LineTo(dc, x2 - size / 4, cy + d / 3 + 1);
    SelectObject(dc, ob);
    SelectObject(dc, op);
    DeleteObject(pen);
}

static void draw_text_cell(const NMLVCUSTOMDRAW *cd, int col, const wchar_t *text, int focused)
{
    HDC dc = cd->nmcd.hdc;
    int row = (int)cd->nmcd.dwItemSpec;
    RECT cell, txt;
    COLORREF bg, fg;
    HGDIOBJ oldf;
    const row_snap *s = snap(row);

    if (!cell_rect(row, col, &cell)) return;
    cell_colors(row, focused, &bg, &fg);
    fill(dc, &cell, bg);
    if (focused) focus_ring(dc, &cell);
    txt = cell;
    txt.left += px(6);
    txt.right -= px(4);
    if (col == COL_KEY && s) {
        int size = px(16);
        COLORREF kc = s->key_state == KT_KEY_PRESENT ? KEY_OK : s->key_state == KT_KEY_MISSING ? KEY_MISSING : KEY_NONE;
        draw_key(dc, txt.left, (cell.top + cell.bottom) / 2, size, kc);
        txt.left += size + px(6);
        if (s->key_state == KT_KEY_NONE && !focused && !row_selected(row)) fg = GetSysColor(COLOR_GRAYTEXT);
    }
    oldf = SelectObject(dc, g.font);
    SetBkMode(dc, TRANSPARENT);
    SetTextColor(dc, fg);
    DrawTextW(dc, text ? text : L"", -1, &txt, DT_SINGLELINE | DT_VCENTER | DT_END_ELLIPSIS | DT_NOPREFIX);
    SelectObject(dc, oldf);
}

static void draw_ping_cell(const NMLVCUSTOMDRAW *cd)
{
    HDC dc = cd->nmcd.hdc;
    int row = (int)cd->nmcd.dwItemSpec;
    RECT cell, btn;
    COLORREF bg, fg;
    HGDIOBJ oldf;
    const row_snap *s = snap(row);
    int off = !s || s->pinging;

    if (!cell_rect(row, COL_PING, &cell)) return;
    cell_colors(row, 0, &bg, &fg);
    fill(dc, &cell, bg);
    btn = cell;
    InflateRect(&btn, -px(4), -px(3));
    DrawFrameControl(dc, &btn, DFC_BUTTON, DFCS_BUTTONPUSH | (off ? DFCS_INACTIVE : 0));
    oldf = SelectObject(dc, g.font);
    SetBkMode(dc, TRANSPARENT);
    SetTextColor(dc, GetSysColor(off ? COLOR_GRAYTEXT : COLOR_BTNTEXT));
    DrawTextW(dc, off ? L"..." : L"Ping", -1, &btn, DT_SINGLELINE | DT_VCENTER | DT_CENTER | DT_NOPREFIX);
    SelectObject(dc, oldf);
}

static LRESULT on_list_notify(const NMHDR *h, LPARAM lp)
{
    switch (h->code) {
    case NM_CUSTOMDRAW: {
        NMLVCUSTOMDRAW *cd = (NMLVCUSTOMDRAW *)lp;
        int row = (int)cd->nmcd.dwItemSpec;
        const row_snap *s;
        switch (cd->nmcd.dwDrawStage) {
        case CDDS_PREPAINT:
            return CDRF_NOTIFYITEMDRAW;
        case CDDS_ITEMPREPAINT:
            return CDRF_NOTIFYSUBITEMDRAW;
        case CDDS_ITEMPREPAINT | CDDS_SUBITEM:
            s = snap(row);
            if (cd->iSubItem == COL_ROLES && row == g.frow && g.fcol == COL_ROLES) {
                draw_text_cell(cd, COL_ROLES, s ? s->roles : L"", 1);   /* focused: yellow, 2px border */
                return CDRF_SKIPDEFAULT;
            }
            if (cd->iSubItem == COL_KEY) {
                draw_text_cell(cd, COL_KEY, s ? s->key : L"", row == g.frow && g.fcol == COL_KEY);
                return CDRF_SKIPDEFAULT;
            }
            if (cd->iSubItem == COL_PING) {
                draw_ping_cell(cd);
                return CDRF_SKIPDEFAULT;
            }
            /* every other cell: the list draws it (plain text); a failed ping in red */
            cd->clrText = (cd->iSubItem == COL_LAST && s && s->ping_failed && !row_selected(row)) ? TEXT_BAD : CLR_DEFAULT;
            return CDRF_NEWFONT;
        default:
            return CDRF_DODEFAULT;
        }
    }
    case LVN_ITEMCHANGED: {
        const NMLISTVIEW *nm = (const NMLISTVIEW *)lp;
        /* the check box = Enabled.  uOldState image 0: the item was just inserted, not clicked. */
        if (!g.sync && (nm->uChanged & LVIF_STATE) && nm->iItem >= 0
            && ((nm->uNewState ^ nm->uOldState) & LVIS_STATEIMAGEMASK) && (nm->uOldState & LVIS_STATEIMAGEMASK)) {
            int on = ((nm->uNewState & LVIS_STATEIMAGEMASK) >> 12) == 2;
            if (g_events && g_events->on_edit_enabled) g_events->on_edit_enabled(g_events->ctx, nm->iItem, on);
        }
        if ((nm->uChanged & LVIF_STATE) && nm->iItem >= 0 && (nm->uNewState & LVIS_SELECTED)
            && !(nm->uOldState & LVIS_SELECTED)) {
            if (g.fcol >= 0 && nm->iItem != g.frow) set_focus_cell(nm->iItem, g.fcol);   /* the focus follows the row */
            update_info();
        }
        return 0;
    }
    case NM_CLICK: {
        const NMITEMACTIVATE *ia = (const NMITEMACTIVATE *)lp;
        int row = ia->iItem, col = ia->iSubItem;
        if (row < 0) { set_focus_cell(-1, -1); return 0; }
        if (col == COL_ROLES || col == COL_KEY) {
            if (g.busy) return 0;
            if (row == g.frow && col == g.fcol) {
                /* second click: open - unless this very click just closed the popup of this row */
                if (!(col == COL_ROLES && row == g.pop_closed_row && GetTickCount() - g.pop_closed_at < 300))
                    activate_cell(row, col);
            } else {
                set_focus_cell(row, col);   /* first click: focus only */
            }
            return 0;
        }
        set_focus_cell(-1, -1);
        if (col == COL_PING) {
            const row_snap *s = snap(row);
            if (s && !s->pinging && g_events && g_events->on_edit_ping) g_events->on_edit_ping(g_events->ctx, row);
        }
        return 0;
    }
    case NM_KILLFOCUS:
    case NM_SETFOCUS:
        InvalidateRect(g.list, NULL, FALSE);   /* the drawn cells follow the selection colours */
        return 0;
    case LVN_BEGINSCROLL:
        kedit_close(1);                        /* the field would stay where the cell was */
        return 0;
    case LVN_GETINFOTIPW: {
        NMLVGETINFOTIPW *tip = (NMLVGETINFOTIPW *)lp;
        const row_snap *s = snap(tip->iItem);
        if (s && tip->pszText && tip->cchTextMax > 0) {
            _snwprintf(tip->pszText, (size_t)tip->cchTextMax, L"%ls\nStatus: %ls - %ls\nKey: %ls%ls",
                       s->name_w ? s->name_w : L"", (s->status && s->status[0]) ? s->status : L"?",
                       s->reason ? s->reason : L"", s->key ? s->key : L"", key_word(s->key_state));
            tip->pszText[tip->cchTextMax - 1] = L'\0';
        }
        return 0;
    }
    default:
        return 0;
    }
}

static LRESULT CALLBACK edit_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_SIZE:
        layout();
        return 0;
    case WM_GETMINMAXINFO: {
        MINMAXINFO *mm = (MINMAXINFO *)lp;
        mm->ptMinTrackSize.x = px(700);
        mm->ptMinTrackSize.y = px(320);
        return 0;
    }
    case WM_DPICHANGED: {
        const RECT *r = (const RECT *)lp;
        g.dpi = HIWORD(wp) ? HIWORD(wp) : 96;
        if (g.font && g.font_owned) DeleteObject(g.font);
        g.font = message_font(g.dpi, &g.font_owned);
        apply_font();
        SetWindowPos(hwnd, NULL, r->left, r->top, r->right - r->left, r->bottom - r->top, SWP_NOZORDER | SWP_NOACTIVATE);
        layout();
        return 0;
    }
    case WM_NOTIFY: {
        const NMHDR *h = (const NMHDR *)lp;
        if (h->hwndFrom == g.list) return on_list_notify(h, lp);
        if (g.list && h->hwndFrom == (HWND)SendMessageW(g.list, LVM_GETHEADER, 0, 0)
            && (h->code == HDN_BEGINTRACKW || h->code == HDN_BEGINTRACKA))
            kedit_close(1);                 /* a column is resized: the field would not follow */
        break;
    }
    case WM_COMMAND:
        if (HIWORD(wp) == BN_CLICKED && g_events) {
            switch (LOWORD(wp)) {
            case ID_SAVE:    if (g_events->on_edit_save) g_events->on_edit_save(g_events->ctx); break;
            case ID_CANCEL:  if (g_events->on_edit_cancel) g_events->on_edit_cancel(g_events->ctx); break;
            case ID_REFRESH: if (g_events->on_dialog_button) g_events->on_dialog_button(g_events->ctx, "models", "refresh"); break;
            case ID_PINGALL: if (g_events->on_edit_ping) g_events->on_edit_ping(g_events->ctx, -1); break;
            default: break;
            }
        }
        return 0;
    case WM_CLOSE:
        pop_close(0);          /* closing drops what an open editor holds (the presenter drops the rest) */
        kedit_close(0);
        DestroyWindow(hwnd);
        return 0;
    case WM_DESTROY:
        pop_close(0);
        kedit_close(0);
        if (g_events && g_events->on_edit_closed) g_events->on_edit_closed(g_events->ctx);
        if (g.font && g.font_owned) DeleteObject(g.font);
        g.font = NULL;
        g.hwnd = g.list = g.status = g.info = g.save = g.cancel = g.refresh = g.pingall = NULL;
        g.frow = g.fcol = -1;
        snapshot_free();
        return 0;
    default:
        break;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

static int register_classes(void)
{
    WNDCLASSEXW wc;
    if (g_class_registered) return 0;
    memset(&wc, 0, sizeof wc);
    wc.cbSize = sizeof wc;
    wc.lpfnWndProc = edit_proc;
    wc.hInstance = g_hinst;
    wc.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_ARROW);
    wc.hIcon = (HICON)LoadImageW(g_hinst, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXICON),
                                 GetSystemMetrics(SM_CYICON), LR_DEFAULTCOLOR);
    wc.hIconSm = (HICON)LoadImageW(g_hinst, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXSMICON),
                                   GetSystemMetrics(SM_CYSMICON), LR_DEFAULTCOLOR);
    wc.hbrBackground = (HBRUSH)(COLOR_BTNFACE + 1);
    wc.lpszClassName = EDIT_CLASS;
    if (!RegisterClassExW(&wc) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS) return -1;
    wc.lpfnWndProc = pop_proc;
    wc.hIcon = NULL;
    wc.hIconSm = NULL;
    wc.hbrBackground = (HBRUSH)(COLOR_WINDOW + 1);
    wc.lpszClassName = POP_CLASS;
    if (!RegisterClassExW(&wc) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS) return -1;
    g_class_registered = 1;
    return 0;
}

static HWND child(const wchar_t *cls, const wchar_t *text, DWORD style, DWORD ex, int id)
{
    return CreateWindowExW(ex, cls, text, WS_CHILD | WS_VISIBLE | style, 0, 0, 10, 10, g.hwnd, (HMENU)(UINT_PTR)id,
                           g_hinst, NULL);
}

static int create_window(void)
{
    static const wchar_t *const heads[COL_COUNT] = { L"Enabled", L"Name", L"Roles", L"Key", L"Status", L"Last check",
                                                     L"Ping", L"Context", L"Max out" };
    static const int widths[COL_COUNT] = { 70, 170, 220, 230, 80, 110, 64, 70, 70 };
    HIMAGELIST il;
    int c;

    if (register_classes() != 0) return -1;
    g.frow = g.fcol = -1;
    g.pop_closed_row = -1;
    g.dpi = wd_dpi_for_window(NULL);
    g.hwnd = CreateWindowExW(0, EDIT_CLASS, L"kiko - Edit models", WS_OVERLAPPEDWINDOW, CW_USEDEFAULT, CW_USEDEFAULT,
                             px(1140), px(520), NULL, NULL, g_hinst, NULL);
    if (!g.hwnd) return -1;
    g.dpi = wd_dpi_for_window(g.hwnd);
    g.font = message_font(g.dpi, &g.font_owned);
    g.status = child(L"STATIC", L"", SS_LEFT | SS_NOPREFIX | SS_ENDELLIPSIS, 0, ID_STATUS);
    g.list = child(WC_LISTVIEWW, L"", WS_TABSTOP | WS_BORDER | WS_CLIPCHILDREN | LVS_REPORT | LVS_SHOWSELALWAYS | LVS_SINGLESEL,
                   WS_EX_CLIENTEDGE, ID_LIST);
    g.info = child(L"STATIC", L"", SS_LEFT | SS_NOPREFIX | SS_ENDELLIPSIS, 0, ID_INFO);
    g.save = child(L"BUTTON", L"Save changes", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_SAVE);
    g.cancel = child(L"BUTTON", L"Cancel", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_CANCEL);
    g.refresh = child(L"BUTTON", L"Refresh", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_REFRESH);
    g.pingall = child(L"BUTTON", L"Ping all", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_PINGALL);
    if (!g.list || !g.status || !g.info || !g.save || !g.cancel || !g.refresh || !g.pingall) {
        DestroyWindow(g.hwnd);
        return -1;
    }
    SendMessageW(g.list, LVM_SETEXTENDEDLISTVIEWSTYLE, LVS_EX_CHECKBOXES | LVS_EX_FULLROWSELECT | LVS_EX_INFOTIP,
                 LVS_EX_CHECKBOXES | LVS_EX_FULLROWSELECT | LVS_EX_INFOTIP);
    /* an empty image list only makes the rows tall enough for the drawn Ping button and the editors */
    il = ImageList_Create(1, px(26), ILC_COLOR32, 1, 1);
    if (il) SendMessageW(g.list, LVM_SETIMAGELIST, LVSIL_SMALL, (LPARAM)il);
    for (c = 0; c < COL_COUNT; c++) lv_add_column(g.list, c, heads[c], px(widths[c]));
    apply_font();
    layout();
    return 0;
}

/* ---------------------------------------------------------------- public API (win_internal.h) */

void we_set_events(const kt_events *events) { g_events = events; }

int we_init(HINSTANCE hinst)
{
    g_hinst = hinst;
    g.frow = g.fcol = -1;
    g.pop_closed_row = -1;
    return 0;
}

void we_show(const kt_edit *e, int focus)
{
    int created = 0, r, n;
    wchar_t *w;

    if (!g.hwnd) {
        if (create_window() != 0) return;
        created = 1;
    }
    snapshot_take(e);
    g.busy = kt_edit_busy(e);
    n = kt_edit_nmodels(e);

    g.sync++;
    SendMessageW(g.list, WM_SETREDRAW, FALSE, 0);
    while ((int)SendMessageW(g.list, LVM_GETITEMCOUNT, 0, 0) > n)
        SendMessageW(g.list, LVM_DELETEITEM, (WPARAM)((int)SendMessageW(g.list, LVM_GETITEMCOUNT, 0, 0) - 1), 0);
    for (r = 0; r < n; r++) {
        char name[160], last[64];
        if ((int)SendMessageW(g.list, LVM_GETITEMCOUNT, 0, 0) <= r) {
            LVITEMW it;
            memset(&it, 0, sizeof it);
            it.mask = LVIF_TEXT;
            it.iItem = r;
            it.pszText = (wchar_t *)L"";
            SendMessageW(g.list, LVM_INSERTITEMW, 0, (LPARAM)&it);
        }
        lv_set_check(g.list, r, kt_edit_enabled(e, r));
        snprintf(name, sizeof name, "%s%s", kt_edit_model_name(e, r), kt_edit_row_dirty(e, r) ? " *" : "");
        lv_set_text(g.list, r, COL_NAME, name);
        lv_set_text(g.list, r, COL_ROLES, kt_edit_roles_text(e, r));
        lv_set_text(g.list, r, COL_KEY, kt_edit_key_text(e, r));
        lv_set_text(g.list, r, COL_STATUS, kt_edit_model_status(e, r));
        kt_edit_last_check(e, r, last, sizeof last);
        lv_set_text(g.list, r, COL_LAST, last);
        lv_set_text(g.list, r, COL_PING, "");
        lv_set_text(g.list, r, COL_CONTEXT, kt_edit_model_context(e, r));
        lv_set_text(g.list, r, COL_MAXOUT, kt_edit_model_maxout(e, r));
    }
    SendMessageW(g.list, WM_SETREDRAW, TRUE, 0);
    InvalidateRect(g.list, NULL, TRUE);
    g.sync--;
    if (g.frow >= n) set_focus_cell(-1, -1);

    w = kt_win_widen(kt_edit_status(e));
    SetWindowTextW(g.status, w ? w : L"");
    free(w);
    EnableWindow(g.list, !g.busy);
    EnableWindow(g.save, !g.busy);
    EnableWindow(g.cancel, !g.busy);
    EnableWindow(g.refresh, !g.busy);
    /* an open editor follows its model: a reload that moved the rows (or a save) closes it without change */
    if (g.pop && (g.busy || g.ncls != g.pop_ncls || strcmp(row_name(g.pop_row), g.pop_model) != 0)) pop_close(0);
    else if (g.pop) pop_fill();           /* the primary label may have changed; the pending ticks stay */
    if (g.kedit && (g.busy || strcmp(row_name(g.kedit_row), g.kedit_model) != 0)) kedit_close(0);
    update_info();

    if (created || focus) {
        if (IsIconic(g.hwnd)) ShowWindow(g.hwnd, SW_RESTORE);
        else ShowWindow(g.hwnd, SW_SHOW);
        SetForegroundWindow(g.hwnd);
    }
}

void we_close(void)
{
    pop_close(0);
    kedit_close(0);
    if (g.hwnd) DestroyWindow(g.hwnd);
    snapshot_free();
}

/* Keys of the table, before IsDialogMessage turns Enter / Esc into default-button commands. */
static int list_key(const MSG *msg)
{
    int sel;
    if (msg->message != WM_KEYDOWN || msg->hwnd != g.list) return 0;
    sel = selected_row();
    switch (msg->wParam) {
    case VK_RETURN:
    case VK_F2:
    case VK_F4:
        if (sel < 0 || g.busy) return 1;
        if (g.fcol >= 0 && g.frow == sel) activate_cell(sel, g.fcol);   /* the focused cell: open its editor */
        else set_focus_cell(sel, COL_ROLES);                             /* first Enter: focus Roles */
        return 1;
    case VK_LEFT:
    case VK_RIGHT:
        if (g.fcol < 0 || sel < 0) return 0;
        set_focus_cell(sel, g.fcol == COL_ROLES ? COL_KEY : COL_ROLES);
        return 1;
    case VK_ESCAPE:
        if (g.fcol < 0) return 0;
        set_focus_cell(-1, -1);
        return 1;
    default:
        return 0;
    }
}

int we_is_message(MSG *msg)
{
    if (g.hwnd && msg->hwnd && (msg->hwnd == g.hwnd || IsChild(g.hwnd, msg->hwnd))) {
        if (list_key(msg)) return 1;
        return IsDialogMessageW(g.hwnd, msg) ? 1 : 0;
    }
    return 0;
}
