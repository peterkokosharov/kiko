/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-opus-5-5
 *
 * win_exchange.c - the native "Export / Import" window (tray menu "Export / Import...").  Same steps and texts as the
 * tk tray's wizard (tray/tk/wizard.py), on one page:
 *   - Export: pick the format, "Export and save as..." asks for a file (standard Save dialog), the presenter fetches
 *     GET /kiko/v1/export?format=..., this file writes it.
 *   - Import: "Pick file and preview..." (standard Open dialog) reads the file and runs a dry run
 *     (POST /kiko/v1/import?dry_run=1): the list shows what would change; "Apply" (enabled only after an error-free
 *     dry run that changes something) sends it with dry_run=0.  Changing an option drops the preview and runs it again.
 *   - Doctor: GET /kiko/v1/doctor (no live ping here; Ping all in Edit models pings every model).
 * Key values never travel: the server writes key NAMES only and refuses a file that carries a value.
 * The HTTP calls run on the presenter's worker (kt_events.on_exchange); results come back as exchange_done.
 * UI thread only.
 */
#include "win_internal.h"

#include <commctrl.h>
#include <commdlg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#include "kt_exchange.h"
#include "kt_util.h"

#define EX_CLASS     L"KikoTrayExchange"
#define ID_EXPORT    401
#define ID_IMPORT    402
#define ID_DOCTOR    403
#define ID_FORMAT    404
#define ID_RETARGET  405
#define ID_PRUNE     406
#define ID_ACTION    407
#define ID_APPLY     408
#define ID_RESULT    409
#define ID_MSG       410
#define ID_FILE      411
#define ID_LBL_WHAT  412
#define ID_LBL_FMT   413
#define ID_NOTE      414

#define MAX_FILE     (4u * 1024u * 1024u)

typedef struct {
    HWND   hwnd, lbl_what, r_export, r_import, r_doctor, lbl_fmt, format, retarget, prune, action, apply, file, note,
           result, msg, close;
    HFONT  font;
    int    font_owned;
    UINT   dpi;
    int    busy;
    wchar_t save_path[MAX_PATH];   /* where the running export goes */
    char  *data;                   /* the picked import file */
    size_t len;
    int    data_fmt;               /* the format the file was picked for */
    int    can_apply;
} ex_win;

static HINSTANCE        g_hinst;
static const kt_events *g_events;
static ex_win           x;
static int              g_registered;

static int px(int v) { return MulDiv(v, (int)(x.dpi ? x.dpi : 96), 96); }

static int mode(void)
{
    if (SendMessageW(x.r_import, BM_GETCHECK, 0, 0) == BST_CHECKED) return ID_IMPORT;
    if (SendMessageW(x.r_doctor, BM_GETCHECK, 0, 0) == BST_CHECKED) return ID_DOCTOR;
    return ID_EXPORT;
}

static int fmt_index(void)
{
    int i = (int)SendMessageW(x.format, CB_GETCURSEL, 0, 0);
    return (i >= 0 && i < KT_EX_NFORMATS) ? i : 0;
}

static void set_msg(const wchar_t *text) { if (x.msg) SetWindowTextW(x.msg, text ? text : L""); }

static void set_msg_utf8(const char *text)
{
    wchar_t *w = kt_win_widen(text ? text : "");
    set_msg(w ? w : L"");
    free(w);
}

static void set_result(const char *text)
{
    wchar_t *w = kt_win_widen_crlf(text ? text : "");
    SetWindowTextW(x.result, w ? w : L"");
    free(w);
}

static void drop_file(void)
{
    free(x.data);
    x.data = NULL;
    x.len = 0;
    x.can_apply = 0;
    SetWindowTextW(x.file, L"");
}

static void sync_controls(void)
{
    int m = mode();
    ShowWindow(x.retarget, m == ID_IMPORT ? SW_SHOW : SW_HIDE);
    ShowWindow(x.prune, m == ID_IMPORT ? SW_SHOW : SW_HIDE);
    ShowWindow(x.apply, m == ID_IMPORT ? SW_SHOW : SW_HIDE);
    ShowWindow(x.file, m == ID_IMPORT ? SW_SHOW : SW_HIDE);
    EnableWindow(x.format, m != ID_DOCTOR && !x.busy);
    SetWindowTextW(x.action, m == ID_EXPORT ? L"Export and save as..." : m == ID_IMPORT ? L"Pick file and preview..."
                                                                                         : L"Run doctor");
    EnableWindow(x.action, !x.busy);
    EnableWindow(x.apply, !x.busy && x.can_apply);
    EnableWindow(x.r_export, !x.busy);
    EnableWindow(x.r_import, !x.busy);
    EnableWindow(x.r_doctor, !x.busy);
}

static void ex_send(kt_ex_action action)
{
    kt_exchange_req rq;
    if (!g_events || !g_events->on_exchange || x.busy) return;
    memset(&rq, 0, sizeof rq);
    rq.action = action;
    rq.fmt = kt_exchange_format_id(action == KT_EX_EXPORT ? fmt_index() : x.data_fmt);
    rq.data = x.data;
    rq.len = x.len;
    rq.retarget = SendMessageW(x.retarget, BM_GETCHECK, 0, 0) == BST_CHECKED;
    rq.prune = SendMessageW(x.prune, BM_GETCHECK, 0, 0) == BST_CHECKED;
    x.busy = 1;
    if (action == KT_EX_APPLY) x.can_apply = 0;   /* an applied import is not applied twice */
    sync_controls();
    set_msg(action == KT_EX_EXPORT ? L"exporting..." : action == KT_EX_PREVIEW
            ? L"checking the file (dry run, nothing is written)..." : action == KT_EX_APPLY ? L"applying..."
            : L"checking...");
    g_events->on_exchange(g_events->ctx, &rq);
}

static void filter_for(int f, wchar_t *buf, size_t n)
{
    /* "kiko XML\0*.xml\0All files\0*.*\0\0" */
    const wchar_t *a = f == 0 ? L"kiko XML (*.xml)" : L"YAML (*.yaml, *.yml)";
    const wchar_t *b = f == 0 ? L"*.xml" : L"*.yaml;*.yml";
    size_t i = 0;
    const wchar_t *parts[4];
    int p;
    parts[0] = a; parts[1] = b; parts[2] = L"All files"; parts[3] = L"*.*";
    for (p = 0; p < 4; p++) {
        size_t l = wcslen(parts[p]);
        if (i + l + 2 >= n) break;
        memcpy(buf + i, parts[p], l * sizeof(wchar_t));
        i += l;
        buf[i++] = L'\0';
    }
    buf[i] = L'\0';
}

static void do_export(void)
{
    OPENFILENAMEW of;
    wchar_t filter[128], *def;
    int f = fmt_index();
    memset(&of, 0, sizeof of);
    def = kt_win_widen(kt_exchange_default_name(f));
    _snwprintf(x.save_path, MAX_PATH, L"%ls", def ? def : L"kiko-models.xml");
    x.save_path[MAX_PATH - 1] = L'\0';
    free(def);
    filter_for(f, filter, sizeof filter / sizeof filter[0]);
    of.lStructSize = sizeof of;
    of.hwndOwner = x.hwnd;
    of.lpstrFilter = filter;
    of.lpstrFile = x.save_path;
    of.nMaxFile = MAX_PATH;
    of.lpstrDefExt = f == 0 ? L"xml" : L"yaml";
    of.Flags = OFN_OVERWRITEPROMPT | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | OFN_EXPLORER;
    if (!GetSaveFileNameW(&of)) {
        set_msg(L"export cancelled");
        return;
    }
    ex_send(KT_EX_EXPORT);
}

static int write_file(const wchar_t *path, const char *data, size_t len)
{
    HANDLE h = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    DWORD done = 0;
    BOOL ok;
    if (h == INVALID_HANDLE_VALUE) return -1;
    ok = WriteFile(h, data, (DWORD)len, &done, NULL);
    CloseHandle(h);
    return (ok && done == (DWORD)len) ? 0 : -1;
}

static char *read_file(const wchar_t *path, size_t *len, const wchar_t **why)
{
    HANDLE h = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    LARGE_INTEGER sz;
    DWORD got = 0;
    char *buf;
    *len = 0;
    if (h == INVALID_HANDLE_VALUE) { *why = L"cannot open the file"; return NULL; }
    if (!GetFileSizeEx(h, &sz) || sz.QuadPart > (LONGLONG)MAX_FILE) {
        CloseHandle(h);
        *why = L"the file is larger than 4 MiB";
        return NULL;
    }
    buf = (char *)malloc((size_t)sz.QuadPart + 1);
    if (!buf) { CloseHandle(h); *why = L"out of memory"; return NULL; }
    if (!ReadFile(h, buf, (DWORD)sz.QuadPart, &got, NULL) || got != (DWORD)sz.QuadPart) {
        CloseHandle(h);
        free(buf);
        *why = L"cannot read the file";
        return NULL;
    }
    CloseHandle(h);
    buf[got] = '\0';
    *len = got;
    return buf;
}

static void do_import_pick(void)
{
    OPENFILENAMEW of;
    wchar_t path[MAX_PATH] = L"", filter[128], label[MAX_PATH + 64];
    const wchar_t *why = L"";
    const wchar_t *base;
    char *utf8;
    int f = fmt_index(), guess;
    memset(&of, 0, sizeof of);
    filter_for(f, filter, sizeof filter / sizeof filter[0]);
    of.lStructSize = sizeof of;
    of.hwndOwner = x.hwnd;
    of.lpstrFilter = filter;
    of.lpstrFile = path;
    of.nMaxFile = MAX_PATH;
    of.Flags = OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | OFN_EXPLORER;
    if (!GetOpenFileNameW(&of)) return;
    drop_file();
    set_result("");
    x.data = read_file(path, &x.len, &why);
    if (!x.data) { set_msg(why); sync_controls(); return; }
    x.data_fmt = f;
    base = wcsrchr(path, L'\\');
    base = base ? base + 1 : path;
    _snwprintf(label, MAX_PATH + 64, L"File: %ls (%lu bytes)", base, (unsigned long)x.len);
    label[MAX_PATH + 63] = L'\0';
    SetWindowTextW(x.file, label);
    utf8 = kt_win_narrow(path);
    guess = kt_exchange_guess_format(utf8);
    free(utf8);
    ex_send(KT_EX_PREVIEW);
    if (guess >= 0 && guess != f) {
        char note[200];
        snprintf(note, sizeof note, "checking...  Note: the name looks like %s, but the chosen format is %s",
                 kt_exchange_format_label(guess), kt_exchange_format_label(f));
        set_msg_utf8(note);
    }
}

static void options_changed(void)
{
    x.can_apply = 0;                   /* the preview was made with other options */
    sync_controls();
    if (x.data && !x.busy) ex_send(KT_EX_PREVIEW);
}

/* ---------------------------------------------------------------- window */

static void layout(void)
{
    RECT rc;
    int m = px(12), gap = px(6), lh = px(22), bh = px(28), w, y, rb = px(110);
    if (!x.hwnd || !GetClientRect(x.hwnd, &rc)) return;
    w = rc.right - 2 * m;
    y = m;
    MoveWindow(x.lbl_what, m, y, px(160), lh, TRUE);
    MoveWindow(x.r_export, m + px(160), y, rb, lh, TRUE);
    MoveWindow(x.r_import, m + px(160) + rb, y, rb, lh, TRUE);
    MoveWindow(x.r_doctor, m + px(160) + 2 * rb, y, rb, lh, TRUE);
    y += lh + gap;
    MoveWindow(x.lbl_fmt, m, y + px(3), px(160), lh, TRUE);
    MoveWindow(x.format, m + px(160), y, px(220), px(200), TRUE);
    y += lh + gap + px(4);
    MoveWindow(x.retarget, m, y, w, lh, TRUE);
    y += lh;
    MoveWindow(x.prune, m, y, w, lh, TRUE);
    y += lh + gap;
    MoveWindow(x.action, m, y, px(200), bh, TRUE);
    MoveWindow(x.apply, m + px(200) + gap, y, px(100), bh, TRUE);
    MoveWindow(x.file, m + px(300) + 2 * gap, y + px(5), w - px(300) - 2 * gap, lh, TRUE);
    y += bh + gap;
    MoveWindow(x.note, m, y, w, lh, TRUE);
    y += lh;
    MoveWindow(x.result, m, y, w, rc.bottom - y - m - bh - gap, TRUE);
    MoveWindow(x.msg, m, rc.bottom - m - bh + px(5), w - px(100) - gap, lh, TRUE);
    MoveWindow(x.close, rc.right - m - px(100), rc.bottom - m - bh, px(100), bh, TRUE);
}

static HWND child(const wchar_t *cls, const wchar_t *text, DWORD style, DWORD ex, int id)
{
    return CreateWindowExW(ex, cls, text, WS_CHILD | WS_VISIBLE | style, 0, 0, 10, 10, x.hwnd, (HMENU)(UINT_PTR)id,
                           g_hinst, NULL);
}

static LRESULT CALLBACK ex_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_SIZE:
        layout();
        return 0;
    case WM_GETMINMAXINFO: {
        MINMAXINFO *mm = (MINMAXINFO *)lp;
        mm->ptMinTrackSize.x = px(620);
        mm->ptMinTrackSize.y = px(420);
        return 0;
    }
    case WM_COMMAND:
        switch (LOWORD(wp)) {
        case ID_EXPORT: case ID_IMPORT: case ID_DOCTOR:
            if (HIWORD(wp) == BN_CLICKED) { set_msg(L""); sync_controls(); }
            return 0;
        case ID_FORMAT:
            if (HIWORD(wp) == CBN_SELCHANGE && x.data) {   /* the file was picked for another format */
                drop_file();
                set_result("");
                set_msg(L"format changed: pick the file again");
                sync_controls();
            }
            return 0;
        case ID_RETARGET: case ID_PRUNE:
            if (HIWORD(wp) == BN_CLICKED) options_changed();
            return 0;
        case ID_ACTION:
            if (HIWORD(wp) != BN_CLICKED || x.busy) return 0;
            if (mode() == ID_EXPORT) do_export();
            else if (mode() == ID_IMPORT) do_import_pick();
            else ex_send(KT_EX_DOCTOR);
            return 0;
        case ID_APPLY:
            if (HIWORD(wp) == BN_CLICKED && x.can_apply && x.data) ex_send(KT_EX_APPLY);
            return 0;
        case IDCANCEL:                     /* Close button and Esc */
            DestroyWindow(hwnd);
            return 0;
        default:
            return 0;
        }
    case WM_CLOSE:
        DestroyWindow(hwnd);
        return 0;
    case WM_DESTROY:
        if (x.font && x.font_owned) DeleteObject(x.font);
        free(x.data);
        memset(&x, 0, sizeof x);   /* a late exchange_done finds no window and is dropped */
        return 0;
    default:
        break;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

static int create_window(void)
{
    HWND all[16];
    int i, f;
    if (!g_registered) {
        WNDCLASSEXW wc;
        memset(&wc, 0, sizeof wc);
        wc.cbSize = sizeof wc;
        wc.lpfnWndProc = ex_proc;
        wc.hInstance = g_hinst;
        wc.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_ARROW);
        wc.hIcon = (HICON)LoadImageW(g_hinst, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXICON),
                                     GetSystemMetrics(SM_CYICON), LR_DEFAULTCOLOR);
        wc.hIconSm = (HICON)LoadImageW(g_hinst, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXSMICON),
                                       GetSystemMetrics(SM_CYSMICON), LR_DEFAULTCOLOR);
        wc.hbrBackground = (HBRUSH)(COLOR_BTNFACE + 1);
        wc.lpszClassName = EX_CLASS;
        if (!RegisterClassExW(&wc) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS) return -1;
        g_registered = 1;
    }
    memset(&x, 0, sizeof x);
    x.dpi = wd_dpi_for_window(NULL);
    x.hwnd = CreateWindowExW(0, EX_CLASS, L"kiko - Export / Import", WS_OVERLAPPEDWINDOW, CW_USEDEFAULT, CW_USEDEFAULT,
                             px(760), px(540), NULL, NULL, g_hinst, NULL);
    if (!x.hwnd) return -1;
    x.dpi = wd_dpi_for_window(x.hwnd);
    x.font = wd_create_message_font(x.dpi);
    x.font_owned = x.font != NULL;
    if (!x.font) x.font = (HFONT)GetStockObject(DEFAULT_GUI_FONT);
    x.lbl_what = child(L"STATIC", L"What do you want to do?", SS_LEFT, 0, ID_LBL_WHAT);
    x.r_export = child(L"BUTTON", L"Export", WS_TABSTOP | WS_GROUP | BS_AUTORADIOBUTTON, 0, ID_EXPORT);
    x.r_import = child(L"BUTTON", L"Import", BS_AUTORADIOBUTTON, 0, ID_IMPORT);
    x.r_doctor = child(L"BUTTON", L"Doctor", BS_AUTORADIOBUTTON, 0, ID_DOCTOR);
    x.lbl_fmt = child(L"STATIC", L"File format:", SS_LEFT | WS_GROUP, 0, ID_LBL_FMT);
    x.format = child(L"COMBOBOX", L"", WS_TABSTOP | WS_VSCROLL | CBS_DROPDOWNLIST, 0, ID_FORMAT);
    x.retarget = child(L"BUTTON", L"re-point existing models (allow_retarget; they are changed and left disabled)",
                       WS_TABSTOP | BS_AUTOCHECKBOX, 0, ID_RETARGET);
    x.prune = child(L"BUTTON", L"delete models that are not in the file", WS_TABSTOP | BS_AUTOCHECKBOX, 0, ID_PRUNE);
    x.action = child(L"BUTTON", L"", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_ACTION);
    x.apply = child(L"BUTTON", L"Apply", WS_TABSTOP | BS_PUSHBUTTON, 0, ID_APPLY);
    x.file = child(L"STATIC", L"", SS_LEFT | SS_NOPREFIX | SS_PATHELLIPSIS, 0, ID_FILE);
    x.note = child(L"STATIC", L"No key value is ever in an exported file; an imported file may not carry one.",
                   SS_LEFT, 0, ID_NOTE);
    x.result = child(L"EDIT", L"", WS_TABSTOP | WS_VSCROLL | ES_MULTILINE | ES_READONLY | ES_AUTOVSCROLL,
                     WS_EX_CLIENTEDGE, ID_RESULT);
    x.msg = child(L"STATIC", L"", SS_LEFT | SS_NOPREFIX | SS_ENDELLIPSIS, 0, ID_MSG);
    x.close = child(L"BUTTON", L"Close", WS_TABSTOP | BS_PUSHBUTTON, 0, IDCANCEL);
    all[0] = x.lbl_what; all[1] = x.r_export; all[2] = x.r_import; all[3] = x.r_doctor; all[4] = x.lbl_fmt;
    all[5] = x.format; all[6] = x.retarget; all[7] = x.prune; all[8] = x.action; all[9] = x.apply; all[10] = x.file;
    all[11] = x.note; all[12] = x.result; all[13] = x.msg; all[14] = x.close; all[15] = NULL;
    for (i = 0; i < 15; i++) {
        if (!all[i]) { DestroyWindow(x.hwnd); return -1; }
        SendMessageW(all[i], WM_SETFONT, (WPARAM)x.font, TRUE);
    }
    SendMessageW(x.result, EM_SETLIMITTEXT, 0, 0);
    for (f = 0; f < KT_EX_NFORMATS; f++) {
        wchar_t *w = kt_win_widen(kt_exchange_format_label(f));
        SendMessageW(x.format, CB_ADDSTRING, 0, (LPARAM)(w ? w : L"?"));
        free(w);
    }
    SendMessageW(x.format, CB_SETCURSEL, 0, 0);
    SendMessageW(x.r_export, BM_SETCHECK, BST_CHECKED, 0);
    sync_controls();
    layout();
    return 0;
}

/* ---------------------------------------------------------------- public API (win_internal.h) */

int  wx_init(HINSTANCE hinst) { g_hinst = hinst; return 0; }
void wx_set_events(const kt_events *events) { g_events = events; }

void wx_show(void)
{
    if (!x.hwnd && create_window() != 0) return;
    if (IsIconic(x.hwnd)) ShowWindow(x.hwnd, SW_RESTORE);
    else ShowWindow(x.hwnd, SW_SHOW);
    SetForegroundWindow(x.hwnd);   /* opened from the tray menu by the user */
}

void wx_done(const kt_exchange_result *r)
{
    if (!x.hwnd || !r) return;     /* the window was closed meanwhile */
    x.busy = 0;
    switch (r->action) {
    case KT_EX_EXPORT:
        if (!r->ok) {
            set_msg_utf8(r->message);
        } else if (write_file(x.save_path, r->data, r->len) != 0) {
            set_msg(L"cannot write the file (is it open in another program?)");
        } else {
            wchar_t buf[MAX_PATH + 64];
            _snwprintf(buf, MAX_PATH + 64, L"%lu bytes written to %ls", (unsigned long)r->len, x.save_path);
            buf[MAX_PATH + 63] = L'\0';
            set_msg(buf);
        }
        break;
    case KT_EX_PREVIEW:
        set_result(r->text);
        x.can_apply = r->can_apply && x.data != NULL;
        set_msg_utf8(r->message);
        break;
    case KT_EX_APPLY:
        set_result(r->text);
        x.can_apply = 0;
        set_msg_utf8(r->message);
        break;
    case KT_EX_DOCTOR:
        if (r->text && r->text[0]) set_result(r->text);
        set_msg_utf8(r->message);
        break;
    default:
        break;
    }
    sync_controls();
}

void wx_close(void)
{
    if (x.hwnd) DestroyWindow(x.hwnd);
}

int wx_is_message(MSG *msg)
{
    if (x.hwnd && msg->hwnd && (msg->hwnd == x.hwnd || IsChild(x.hwnd, msg->hwnd)))
        return IsDialogMessageW(x.hwnd, msg) ? 1 : 0;
    return 0;
}
