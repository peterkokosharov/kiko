/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-opus-5-5
 *
 * win_util.c - small ListView and drawing helpers shared by the Edit models window (win_edit.c) and the model dialog
 * (win_model.c).  UI thread only.
 */
#include "win_internal.h"

#include <commctrl.h>
#include <stdlib.h>
#include <string.h>

void wu_lv_set_textw(HWND lv, int item, int sub, const wchar_t *text)
{
    LVITEMW it;
    memset(&it, 0, sizeof it);
    it.iSubItem = sub;
    it.pszText = (wchar_t *)(text ? text : L"");
    SendMessageW(lv, LVM_SETITEMTEXTW, (WPARAM)item, (LPARAM)&it);
}

void wu_lv_set_check(HWND lv, int item, int on)
{
    LVITEMW it;
    memset(&it, 0, sizeof it);
    it.stateMask = LVIS_STATEIMAGEMASK;
    it.state = INDEXTOSTATEIMAGEMASK(on ? 2 : 1);
    SendMessageW(lv, LVM_SETITEMSTATE, (WPARAM)item, (LPARAM)&it);
}

int wu_lv_get_check(HWND lv, int item)
{
    UINT st = (UINT)SendMessageW(lv, LVM_GETITEMSTATE, (WPARAM)item, LVIS_STATEIMAGEMASK);
    return ((st & LVIS_STATEIMAGEMASK) >> 12) == 2;
}

void wu_lv_add_column(HWND lv, int idx, const wchar_t *name, int width)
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

/* insert or replace the text of item (column 0) */
void wu_lv_put_item(HWND lv, int item, const wchar_t *text)
{
    LVITEMW it;
    memset(&it, 0, sizeof it);
    it.pszText = (wchar_t *)(text ? text : L"");
    if ((int)SendMessageW(lv, LVM_GETITEMCOUNT, 0, 0) <= item) {
        it.mask = LVIF_TEXT;
        it.iItem = item;
        SendMessageW(lv, LVM_INSERTITEMW, 0, (LPARAM)&it);
    } else {
        SendMessageW(lv, LVM_SETITEMTEXTW, (WPARAM)item, (LPARAM)&it);
    }
}

void wu_fill(HDC dc, const RECT *rc, COLORREF c)
{
    HBRUSH b = CreateSolidBrush(c);
    if (b) { FillRect(dc, rc, b); DeleteObject(b); }
}

void wu_frame(HDC dc, const RECT *rc, COLORREF c, int thickness)
{
    HBRUSH b = CreateSolidBrush(c);
    RECT r = *rc;
    int i;
    if (!b) return;
    for (i = 0; i < thickness; i++) {
        FrameRect(dc, &r, b);
        InflateRect(&r, -1, -1);
    }
    DeleteObject(b);
}

/* a small key: a ring on the left, a shaft to the right, two teeth down; pen = line width */
void wu_draw_key(HDC dc, int x, int cy, int size, int pen_width, COLORREF color)
{
    int w = pen_width < 2 ? 2 : pen_width, d = size / 2, x1 = x + d, x2 = x + size;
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

/* the text of a control as UTF-8 (malloc'd, "" when empty); NULL when out of memory */
char *wu_get_text(HWND h)
{
    int len = h ? GetWindowTextLengthW(h) : 0;
    wchar_t *w = (wchar_t *)calloc((size_t)len + 1, sizeof *w);
    char *s;
    if (!w) return NULL;
    if (len > 0) GetWindowTextW(h, w, len + 1);
    s = kt_win_narrow(w);
    free(w);
    return s;
}

void wu_set_text(HWND h, const char *utf8)
{
    wchar_t *w = kt_win_widen(utf8 ? utf8 : "");
    SetWindowTextW(h, w ? w : L"");
    free(w);
}
