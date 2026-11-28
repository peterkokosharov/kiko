/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5, claude-opus-5-5
 *
 * win_edit.c - the native "Edit models" window.  A report-mode ListView (LVS_EX_CHECKBOXES: the check box of a row is
 * its Enabled flag) with the columns Enabled, Name, Roles, Status, Context, Max out.  The Roles cell is painted
 * like a drop-down field (selected roles as text, primary first, a combo arrow); a click on it opens a popup window
 * with a second checkbox ListView listing ALL classes.  The popup stays open while several are ticked and closes
 * on a click outside (it loses the activation), Esc or Enter.  All rules (at least one role, primary, dirty state,
 * save) live in the common core (kt_edit.c); this file only renders what the kt_edit getters return and reports
 * the user's clicks through kt_events.  UI thread only.
 */
#include "win_internal.h"

#include <commctrl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#include "kt_edit.h"
#include "kt_util.h"

#define EDIT_CLASS  L"KikoTrayEditModels"
#define POP_CLASS   L"KikoTrayRolesPopup"

#define ID_LIST     301
#define ID_STATUS   302
#define ID_SAVE     310
#define ID_CANCEL   311
#define ID_REFRESH  312

enum { COL_ENABLED = 0, COL_NAME, COL_ROLES, COL_STATUS, COL_CONTEXT, COL_MAXOUT, COL_COUNT };

typedef struct {
    HWND   hwnd, list, status, save, cancel, refresh;
    HFONT  font;
    int    font_owned;
    UINT   dpi;
    /* snapshot of the last show (the kt_edit pointer is only valid during the call) */
    int    ncls;
    wchar_t **cls;
    int    nrows;
    unsigned char *has;       /* nrows * ncls: class ticked in the row */
    int   *primary;           /* per row: primary class index, -1 none */
    wchar_t **roles;          /* per row: the roles text */
    char  **names;            /* per row: the model name (UTF-8) */
    int    busy;
    int    sync;              /* > 0 while we change the controls ourselves (no events) */
    /* the roles popup */
    HWND   pop, pop_list;
    int    pop_row;
    char   pop_model[160];    /* the model the popup was opened for: a reload that moves the rows closes it */
    DWORD  pop_closed_at;     /* GetTickCount() of the last close, and its row: a click that closed it must not reopen it */
    int    pop_closed_row;
} edit_win;

static HINSTANCE        g_hinst;
static const kt_events *g_events;
static edit_win         g;
static int              g_class_registered;

static int px(int v) { return MulDiv(v, (int)(g.dpi ? g.dpi : 96), 96); }

/* ---------------------------------------------------------------- snapshot */

static void snapshot_free(void)
{
    int i;
    for (i = 0; g.cls && i < g.ncls; i++) free(g.cls[i]);      /* the arrays may be NULL after a failed take */
    free(g.cls);
    for (i = 0; g.roles && i < g.nrows; i++) free(g.roles[i]);
    free(g.roles);
    for (i = 0; g.names && i < g.nrows; i++) free(g.names[i]);
    free(g.names);
    g.names = NULL;
    free(g.has);
    free(g.primary);
    g.cls = NULL; g.roles = NULL; g.has = NULL; g.primary = NULL;
    g.ncls = g.nrows = 0;
}

static void snapshot_take(const kt_edit *e)
{
    int r, c;
    snapshot_free();
    g.ncls = kt_edit_nclasses(e);
    g.nrows = kt_edit_nmodels(e);
    g.cls = (wchar_t **)calloc((size_t)(g.ncls ? g.ncls : 1), sizeof *g.cls);
    g.roles = (wchar_t **)calloc((size_t)(g.nrows ? g.nrows : 1), sizeof *g.roles);
    g.has = (unsigned char *)calloc((size_t)(g.ncls * g.nrows ? g.ncls * g.nrows : 1), 1);
    g.primary = (int *)calloc((size_t)(g.nrows ? g.nrows : 1), sizeof *g.primary);
    g.names = (char **)calloc((size_t)(g.nrows ? g.nrows : 1), sizeof *g.names);
    if (!g.cls || !g.roles || !g.has || !g.primary || !g.names) { snapshot_free(); return; }
    for (c = 0; c < g.ncls; c++) g.cls[c] = kt_win_widen(kt_edit_class_name(e, c));
    for (r = 0; r < g.nrows; r++) {
        g.roles[r] = kt_win_widen(kt_edit_roles_text(e, r));
        g.names[r] = kt_strdup(kt_edit_model_name(e, r));
        g.primary[r] = -1;
        for (c = 0; c < g.ncls; c++) {
            g.has[r * g.ncls + c] = (unsigned char)(kt_edit_has_role(e, r, c) ? 1 : 0);
            if (kt_edit_is_primary(e, r, c)) g.primary[r] = c;
        }
    }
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

/* ---------------------------------------------------------------- the roles popup */

static void pop_close(void)
{
    if (g.pop) {
        HWND h = g.pop;
        g.pop_closed_at = GetTickCount();
        g.pop_closed_row = g.pop_row;
        g.pop = NULL;        /* first: WM_ACTIVATE / WM_DESTROY re-enter */
        g.pop_list = NULL;
        DestroyWindow(h);
    }
}

static void pop_fill(void)
{
    int c;
    if (!g.pop_list || g.pop_row < 0 || g.pop_row >= g.nrows) return;
    g.sync++;
    for (c = 0; c < g.ncls; c++) {
        wchar_t label[96];
        LVITEMW it;
        if (g.primary[g.pop_row] == c) _snwprintf(label, 96, L"%ls  (primary)", g.cls[c] ? g.cls[c] : L"");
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
        lv_set_check(g.pop_list, c, g.has[g.pop_row * g.ncls + c]);
    }
    while ((int)SendMessageW(g.pop_list, LVM_GETITEMCOUNT, 0, 0) > g.ncls)   /* the class list got shorter */
        SendMessageW(g.pop_list, LVM_DELETEITEM, (WPARAM)((int)SendMessageW(g.pop_list, LVM_GETITEMCOUNT, 0, 0) - 1), 0);
    g.sync--;
}

static void pop_item_toggled(int cls, int on)
{
    if (g.sync || g.pop_row < 0 || !g_events || !g_events->on_edit_role) return;
    g_events->on_edit_role(g_events->ctx, g.pop_row, cls, on);
}

static LRESULT CALLBACK pop_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_ACTIVATE:
        if (LOWORD(wp) == WA_INACTIVE) pop_close();        /* a click outside, Alt+Tab, ... */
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
        if (h->hwndFrom != g.pop_list || !g.pop_list) break;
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
            if (kd->wVKey == VK_ESCAPE || kd->wVKey == VK_RETURN) pop_close();
            return 0;
        }
        break;
    }
    case WM_CLOSE:
        pop_close();
        return 0;
    default:
        break;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

static void pop_open(int row)
{
    RECT cell;
    POINT pt;
    int w, h, rows;

    pop_close();
    if (row < 0 || row >= g.nrows || g.ncls <= 0 || g.busy) return;
    memset(&cell, 0, sizeof cell);
    cell.top = COL_ROLES;
    cell.left = LVIR_BOUNDS;
    if (!SendMessageW(g.list, LVM_GETSUBITEMRECT, (WPARAM)row, (LPARAM)&cell)) return;
    pt.x = cell.left;
    pt.y = cell.bottom;
    ClientToScreen(g.list, &pt);
    rows = g.ncls > 10 ? 10 : g.ncls;
    w = cell.right - cell.left;
    if (w < px(200)) w = px(200);
    h = rows * px(24) + px(6);

    g.pop_row = row;
    snprintf(g.pop_model, sizeof g.pop_model, "%s", (g.names && g.names[row]) ? g.names[row] : "");
    g.pop = CreateWindowExW(WS_EX_TOOLWINDOW, POP_CLASS, L"", WS_POPUP | WS_BORDER, pt.x, pt.y, w, h, g.hwnd, NULL,
                            g_hinst, NULL);
    if (!g.pop) return;
    g.pop_list = CreateWindowExW(0, WC_LISTVIEWW, L"", WS_CHILD | WS_VISIBLE | LVS_REPORT | LVS_NOCOLUMNHEADER | LVS_SINGLESEL
                                 | LVS_SHOWSELALWAYS, 0, 0, w, h, g.pop, (HMENU)(UINT_PTR)ID_LIST, g_hinst, NULL);
    if (!g.pop_list) { pop_close(); return; }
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

/* ---------------------------------------------------------------- main window */

static void layout(void)
{
    RECT rc;
    int m = px(12), gap = px(8), bh = px(30), bw = px(130), sh = px(24), y;
    if (!g.hwnd || !g.list || !GetClientRect(g.hwnd, &rc)) return;
    MoveWindow(g.status, m, m, rc.right - 2 * m, sh, TRUE);
    y = rc.bottom - m - bh;
    MoveWindow(g.list, m, m + sh + gap, rc.right - 2 * m, y - gap - (m + sh + gap), TRUE);
    MoveWindow(g.save, m, y, bw, bh, TRUE);
    MoveWindow(g.cancel, m + bw + gap, y, bw - px(30), bh, TRUE);
    MoveWindow(g.refresh, m + 2 * bw + gap * 2 - px(30), y, bw - px(30), bh, TRUE);
}

static HFONT message_font(UINT dpi, int *owned)
{
    HFONT f = wd_create_message_font(dpi);
    *owned = f != NULL;
    return f ? f : (HFONT)GetStockObject(DEFAULT_GUI_FONT);
}

static void apply_font(void)
{
    HWND all[5];
    int i;
    all[0] = g.list; all[1] = g.status; all[2] = g.save; all[3] = g.cancel; all[4] = g.refresh;
    for (i = 0; i < 5; i++)
        if (all[i]) SendMessageW(all[i], WM_SETFONT, (WPARAM)g.font, TRUE);
}

static void draw_roles_cell(const NMLVCUSTOMDRAW *cd)
{
    HDC dc = cd->nmcd.hdc;
    int row = (int)cd->nmcd.dwItemSpec;
    RECT cell, field, arrow, txt;
    HBRUSH bg = GetSysColorBrush(g.busy ? COLOR_BTNFACE : COLOR_WINDOW);
    HGDIOBJ oldf;
    const wchar_t *text = (row >= 0 && row < g.nrows && g.roles[row]) ? g.roles[row] : L"";

    memset(&cell, 0, sizeof cell);
    cell.top = COL_ROLES;
    cell.left = LVIR_BOUNDS;
    if (!SendMessageW(g.list, LVM_GETSUBITEMRECT, (WPARAM)row, (LPARAM)&cell)) return;
    FillRect(dc, &cell, GetSysColorBrush(COLOR_WINDOW));            /* the row background, whatever the selection */
    field = cell;
    InflateRect(&field, -px(3), -px(2));
    FillRect(dc, &field, bg);
    FrameRect(dc, &field, GetSysColorBrush(COLOR_GRAYTEXT));
    arrow = field;
    InflateRect(&arrow, -1, -1);
    arrow.left = arrow.right - GetSystemMetrics(SM_CXVSCROLL);
    DrawFrameControl(dc, &arrow, DFC_SCROLL, DFCS_SCROLLCOMBOBOX | (g.busy ? DFCS_INACTIVE : 0));
    txt = field;
    txt.left += px(6);
    txt.right = arrow.left - px(4);
    oldf = SelectObject(dc, g.font);
    SetBkMode(dc, TRANSPARENT);
    SetTextColor(dc, GetSysColor(g.busy ? COLOR_GRAYTEXT : COLOR_WINDOWTEXT));
    DrawTextW(dc, text, -1, &txt, DT_SINGLELINE | DT_VCENTER | DT_END_ELLIPSIS | DT_NOPREFIX);
    SelectObject(dc, oldf);
}

static LRESULT on_list_notify(const NMHDR *h, LPARAM lp)
{
    switch (h->code) {
    case NM_CUSTOMDRAW: {
        const NMLVCUSTOMDRAW *cd = (const NMLVCUSTOMDRAW *)lp;
        switch (cd->nmcd.dwDrawStage) {
        case CDDS_PREPAINT:
            return CDRF_NOTIFYITEMDRAW;
        case CDDS_ITEMPREPAINT:
            return CDRF_NOTIFYSUBITEMDRAW;
        case CDDS_ITEMPREPAINT | CDDS_SUBITEM:
            if (cd->iSubItem == COL_ROLES) {
                draw_roles_cell(cd);
                return CDRF_SKIPDEFAULT;
            }
            return CDRF_DODEFAULT;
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
        return 0;
    }
    case NM_CLICK: {
        const NMITEMACTIVATE *ia = (const NMITEMACTIVATE *)lp;
        if (ia->iItem >= 0 && ia->iSubItem == COL_ROLES
            && !(ia->iItem == g.pop_closed_row && GetTickCount() - g.pop_closed_at < 300))
            pop_open(ia->iItem);
        return 0;
    }
    case LVN_KEYDOWN: {
        const NMLVKEYDOWN *kd = (const NMLVKEYDOWN *)lp;
        if (kd->wVKey == VK_F4) {                                /* keyboard: open the drop-down of the selected row */
            int sel = (int)SendMessageW(g.list, LVM_GETNEXTITEM, (WPARAM)-1, LVNI_SELECTED);
            if (sel >= 0) pop_open(sel);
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
        mm->ptMinTrackSize.x = px(560);
        mm->ptMinTrackSize.y = px(300);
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
        break;
    }
    case WM_COMMAND:
        if (HIWORD(wp) == BN_CLICKED && g_events) {
            switch (LOWORD(wp)) {
            case ID_SAVE:    if (g_events->on_edit_save) g_events->on_edit_save(g_events->ctx); break;
            case ID_CANCEL:  if (g_events->on_edit_cancel) g_events->on_edit_cancel(g_events->ctx); break;
            case ID_REFRESH: if (g_events->on_dialog_button) g_events->on_dialog_button(g_events->ctx, "models", "refresh"); break;
            default: break;
            }
        }
        return 0;
    case WM_CLOSE:
        DestroyWindow(hwnd);
        return 0;
    case WM_DESTROY:
        pop_close();
        if (g_events && g_events->on_edit_closed) g_events->on_edit_closed(g_events->ctx);
        if (g.font && g.font_owned) DeleteObject(g.font);
        g.font = NULL;
        g.hwnd = g.list = g.status = g.save = g.cancel = g.refresh = NULL;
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
    static const wchar_t *const heads[COL_COUNT] = { L"Enabled", L"Name", L"Roles", L"Status", L"Context", L"Max out" };
    static const int widths[COL_COUNT] = { 80, 190, 280, 90, 80, 80 };
    HIMAGELIST il;
    int c;

    if (register_classes() != 0) return -1;
    g.dpi = wd_dpi_for_window(NULL);
    g.hwnd = CreateWindowExW(0, EDIT_CLASS, L"kiko - Edit models", WS_OVERLAPPEDWINDOW, CW_USEDEFAULT, CW_USEDEFAULT,
                             px(860), px(500), NULL, NULL, g_hinst, NULL);
    if (!g.hwnd) return -1;
    g.dpi = wd_dpi_for_window(g.hwnd);
    g.font = message_font(g.dpi, &g.font_owned);
    g.status = child(L"STATIC", L"", SS_LEFT | SS_NOPREFIX | SS_ENDELLIPSIS, 0, ID_STATUS);
    g.list = child(WC_LISTVIEWW, L"", WS_TABSTOP | WS_BORDER | LVS_REPORT | LVS_SHOWSELALWAYS | LVS_SINGLESEL,
                   WS_EX_CLIENTEDGE, ID_LIST);
    g.save = child(L"BUTTON", L"Save changes", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_SAVE);
    g.cancel = child(L"BUTTON", L"Cancel", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_CANCEL);
    g.refresh = child(L"BUTTON", L"Refresh", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_REFRESH);
    if (!g.list || !g.status || !g.save || !g.cancel || !g.refresh) { DestroyWindow(g.hwnd); return -1; }
    SendMessageW(g.list, LVM_SETEXTENDEDLISTVIEWSTYLE, LVS_EX_CHECKBOXES | LVS_EX_FULLROWSELECT,
                 LVS_EX_CHECKBOXES | LVS_EX_FULLROWSELECT);
    /* an empty image list only makes the rows tall enough for the drop-down field */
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
        char name[160];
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
        lv_set_text(g.list, r, COL_STATUS, kt_edit_model_status(e, r));
        lv_set_text(g.list, r, COL_CONTEXT, kt_edit_model_context(e, r));
        lv_set_text(g.list, r, COL_MAXOUT, kt_edit_model_maxout(e, r));
    }
    SendMessageW(g.list, WM_SETREDRAW, TRUE, 0);
    InvalidateRect(g.list, NULL, TRUE);
    g.sync--;

    w = kt_win_widen(kt_edit_status(e));
    SetWindowTextW(g.status, w ? w : L"");
    free(w);
    EnableWindow(g.list, !g.busy);
    EnableWindow(g.save, !g.busy);
    EnableWindow(g.cancel, !g.busy);
    EnableWindow(g.refresh, !g.busy);
    if (g.pop && (g.pop_row >= g.nrows || !g.names || !g.names[g.pop_row] || strcmp(g.names[g.pop_row], g.pop_model) != 0))
        pop_close();                      /* a reload moved the rows: the popup would edit another model */
    if (g.busy) pop_close();
    else if (g.pop) pop_fill();           /* a refusal puts the check box back; a poll updates the others */

    if (created || focus) {
        if (IsIconic(g.hwnd)) ShowWindow(g.hwnd, SW_RESTORE);
        else ShowWindow(g.hwnd, SW_SHOW);
        SetForegroundWindow(g.hwnd);
    }
}

void we_close(void)
{
    pop_close();
    if (g.hwnd) DestroyWindow(g.hwnd);
    snapshot_free();
}

int we_is_message(MSG *msg)
{
    if (g.hwnd && msg->hwnd && (msg->hwnd == g.hwnd || IsChild(g.hwnd, msg->hwnd)))
        return IsDialogMessageW(g.hwnd, msg) ? 1 : 0;
    return 0;
}
