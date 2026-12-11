// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
// LLM: claude-sonnet-5-5
/*
 * kiko-tqt3 "Edit models" window - see kiko_models_panel.h.  UNVERIFIED: written without a TQt3/TDE toolchain.
 */

#include "kiko_models_panel.h"
#include "kiko_model_dialog.h"

#include <tqapplication.h>
#include <tqcheckbox.h>
#include <tqevent.h>
#include <tqgrid.h>
#include <tqlabel.h>
#include <tqlayout.h>
#include <tqpushbutton.h>
#include <tqscrollview.h>
#include <tqsignalmapper.h>
#include <tqheader.h>
#include <tqfont.h>
#include <tqmessagebox.h>
#include <tqlineedit.h>

#include <string.h>

namespace {

const int KIKO_POST_EVENT = TQEvent::User + 17;

struct PostData {
    kt_ui_fn fn;
    void* arg;
};

TQString u8(const char* s) { return TQString::fromUtf8(s ? s : ""); }

}  // namespace

/* ---------------------------------------------------------------- the pop-up list of classes */

class KikoRoleItem : public TQCheckListItem
{
public:
    KikoRoleItem(KikoRolesPopup* list, TQListViewItem* after, const TQString& text, int cls)
        : TQCheckListItem(list, after, text, TQCheckListItem::CheckBox), m_list(list), m_cls(cls) {}

protected:
    void stateChange(bool on)
    {
        if (!m_list->syncing()) m_list->itemToggled(m_cls, on);
    }

private:
    KikoRolesPopup* m_list;
    int m_cls;
};

KikoRolesPopup::KikoRolesPopup(KikoModelsPanel* owner, int row)
    : TQListView(0, "kiko_roles_popup", TQt::WType_Popup | TQt::WDestructiveClose)
    , m_owner(owner), m_row(row), m_sync(false)
{
    addColumn(TQString::null);
    header()->hide();
    setSorting(-1);
    setSelectionMode(TQListView::Single);
    setFrameStyle(TQFrame::Box | TQFrame::Plain);
    setHScrollBarMode(TQScrollView::AlwaysOff);
}

void KikoRolesPopup::sync(const std::vector<TQString>& classes, const std::vector<char>& checks, int primary)
{
    m_sync = true;
    /* the items are created once, in class order (appended after the previous one); then (re)labelled and (re)ticked */
    TQListViewItem* it = firstChild();
    TQListViewItem* last = 0;
    for (size_t c = 0; c < classes.size(); c++) {
        TQString label = classes[c];
        if ((int)c == primary) label += "  (primary)";
        if (!it) it = new KikoRoleItem(this, last, label, (int)c);
        it->setText(0, label);
        static_cast<TQCheckListItem*>(it)->setOn(c < checks.size() && checks[c] != 0);
        last = it;
        it = it->nextSibling();
    }
    m_sync = false;
}

void KikoRolesPopup::itemToggled(int cls, bool on)
{
    m_owner->roleToggled(m_row, cls, on);
}

void KikoRolesPopup::keyPressEvent(TQKeyEvent* e)
{
    if (e->key() == TQt::Key_Return || e->key() == TQt::Key_Enter || e->key() == TQt::Key_Escape) {
        e->accept();
        close();
        return;
    }
    TQListView::keyPressEvent(e);
}

/* ---------------------------------------------------------------- kt_view bridge */

namespace {

void kv_bind(void* ctx, const kt_events* e) { static_cast<KikoModelsPanel*>(ctx)->bindEvents(e); }
int kv_claim(void*) { return 1; }
void kv_set_state(void*, kt_state, const char*) {}
void kv_set_menu(void*, const kt_menu_item*, int) {}
void kv_show_dialog(void* ctx, const kt_dialog* d) { static_cast<KikoModelsPanel*>(ctx)->showDialog(d); }
void kv_notify(void* ctx, const char* msg) { TQMessageBox::information(static_cast<KikoModelsPanel*>(ctx), "kiko", u8(msg)); }
void kv_open_key_store(void*) {}
void kv_post(void* ctx, kt_ui_fn fn, void* arg) { static_cast<KikoModelsPanel*>(ctx)->postToUi(fn, arg); }
void kv_run(void*) {}
void kv_quit(void*) {}
void kv_show_edit(void* ctx, const struct kt_edit* e, int focus) { static_cast<KikoModelsPanel*>(ctx)->showEdit(e, focus); }
void kv_model_done(void* ctx, const kt_model_result* r) { static_cast<KikoModelsPanel*>(ctx)->modelDone(r); }

}  // namespace

/* ---------------------------------------------------------------- the window */

KikoModelsPanel::KikoModelsPanel(int port, const TQString& token, TQWidget* parent)
    : TQWidget(parent, "kiko_models_panel", TQt::WType_TopLevel)
    , m_port(port), m_token(token), m_presenter(0), m_events(0)
    , m_status(0), m_scroll(0), m_grid(0), m_save(0), m_cancel(0), m_refresh(0), m_pingall(0)
    , m_newModel(0), m_editModel(0), m_deleteModel(0)
    , m_enabledMap(new TQSignalMapper(this)), m_rolesMap(new TQSignalMapper(this))
    , m_pingMap(new TQSignalMapper(this)), m_keyMap(new TQSignalMapper(this))
    , m_selectMap(new TQSignalMapper(this)), m_sync(0), m_selectedRow(-1)
{
    setCaption("kiko - Edit models");
    resize(1000, 480);

    TQVBoxLayout* box = new TQVBoxLayout(this, 6, 4);
    m_status = new TQLabel(this);
    m_status->setMaximumHeight(28);
    box->addWidget(m_status);

    m_scroll = new TQScrollView(this);
    m_scroll->setResizePolicy(TQScrollView::AutoOneFit);
    m_scroll->setHScrollBarMode(TQScrollView::Auto);
    m_scroll->setVScrollBarMode(TQScrollView::Auto);
    box->addWidget(m_scroll, 1);

    TQHBoxLayout* row = new TQHBoxLayout(box, 4);
    m_save = new TQPushButton("Save changes", this);
    m_cancel = new TQPushButton("Cancel", this);
    m_refresh = new TQPushButton("Refresh", this);
    m_pingall = new TQPushButton("Ping all", this);
    m_newModel = new TQPushButton("New model...", this);
    m_editModel = new TQPushButton("Edit model...", this);
    m_deleteModel = new TQPushButton("Delete model", this);
    m_save->setAutoDefault(false);
    m_cancel->setAutoDefault(false);
    m_refresh->setAutoDefault(false);
    m_pingall->setAutoDefault(false);
    m_newModel->setAutoDefault(false);
    m_editModel->setAutoDefault(false);
    m_deleteModel->setAutoDefault(false);
    row->addWidget(m_save);
    row->addWidget(m_cancel);
    row->addWidget(m_refresh);
    row->addWidget(m_pingall);
    row->addStretch(1);
    row->addWidget(m_newModel);
    row->addWidget(m_editModel);
    row->addWidget(m_deleteModel);
    connect(m_save, TQ_SIGNAL(clicked()), this, TQ_SLOT(onSave()));
    connect(m_cancel, TQ_SIGNAL(clicked()), this, TQ_SLOT(onCancel()));
    connect(m_refresh, TQ_SIGNAL(clicked()), this, TQ_SLOT(onRefresh()));
    connect(m_pingall, TQ_SIGNAL(clicked()), this, TQ_SLOT(onPingAll()));
    connect(m_newModel, TQ_SIGNAL(clicked()), this, TQ_SLOT(onNewModel()));
    connect(m_editModel, TQ_SIGNAL(clicked()), this, TQ_SLOT(onEditModel()));
    connect(m_deleteModel, TQ_SIGNAL(clicked()), this, TQ_SLOT(onDeleteModel()));
    connect(m_enabledMap, TQ_SIGNAL(mapped(int)), this, TQ_SLOT(onEnabledToggled(int)));
    connect(m_rolesMap, TQ_SIGNAL(mapped(int)), this, TQ_SLOT(onRolesClicked(int)));
    connect(m_pingMap, TQ_SIGNAL(mapped(int)), this, TQ_SLOT(onPingRow(int)));
    connect(m_keyMap, TQ_SIGNAL(mapped(int)), this, TQ_SLOT(onKeyRow(int)));
    connect(m_selectMap, TQ_SIGNAL(mapped(int)), this, TQ_SLOT(onSelectRow(int)));
}

KikoModelsPanel::~KikoModelsPanel()
{
    if (m_popup) m_popup->close();
    if (m_modelDlg) m_modelDlg->close();
    for (size_t i = 0; i < m_classC.size(); i++) free(m_classC[i]);
    m_classC.clear();
    if (m_presenter) {
        kt_presenter_stop(m_presenter);
        kt_presenter_free(m_presenter);
        m_presenter = 0;
    }
}

void KikoModelsPanel::startPresenter()
{
    if (m_presenter) return;
    kt_view view;
    kt_config cfg;
    memset(&view, 0, sizeof view);
    view.ctx = this;
    view.bind = kv_bind;
    view.claim_single_instance = kv_claim;
    view.set_state = kv_set_state;
    view.set_menu = kv_set_menu;
    view.show_dialog = kv_show_dialog;
    view.notify = kv_notify;
    view.open_key_store = kv_open_key_store;
    view.post_to_ui = kv_post;
    view.run = kv_run;
    view.quit = kv_quit;
    view.show_models_edit = kv_show_edit;
    view.model_done = kv_model_done;
    memset(&cfg, 0, sizeof cfg);
    cfg.port = m_port;
    TQCString tok = m_token.utf8();
    cfg.api_token = m_token.isEmpty() ? 0 : tok.data();
    cfg.token_source = "env KIKO_API_TOKEN or ~/.kiko/api-token";
    cfg.command_text = "-";
    cfg.version = "tqt3";
    cfg.poll_interval_ms = 5000;
    cfg.start_grace_ms = 30000;
    m_presenter = kt_presenter_new(&view, 0, &cfg);   /* strings are copied */
    if (m_presenter && kt_presenter_start(m_presenter) != 0) {
        kt_presenter_free(m_presenter);
        m_presenter = 0;
    }
}

void KikoModelsPanel::openEditor()
{
    startPresenter();
    if (m_presenter && m_events && m_events->on_menu_item)
        m_events->on_menu_item(m_events->ctx, KT_ID_MODELS);   /* the core loads the data and calls showEdit */
}

void KikoModelsPanel::postToUi(kt_ui_fn fn, void* arg)
{
    PostData* d = new PostData;
    d->fn = fn;
    d->arg = arg;
    TQApplication::postEvent(this, new TQCustomEvent((TQEvent::Type)KIKO_POST_EVENT, d));   /* thread-safe in the mt build */
}

void KikoModelsPanel::customEvent(TQCustomEvent* e)
{
    if (e->type() == KIKO_POST_EVENT) {
        PostData* d = static_cast<PostData*>(e->data());
        if (d) { d->fn(d->arg); delete d; }
        return;
    }
    TQWidget::customEvent(e);
}

void KikoModelsPanel::closeEvent(TQCloseEvent* e)
{
    if (m_popup) m_popup->close();
    if (m_events && m_events->on_edit_closed) m_events->on_edit_closed(m_events->ctx);   /* edits are dropped */
    e->accept();   /* the window is only hidden; the next open shows it again */
}

void KikoModelsPanel::buildGrid(int nrows)
{
    static const char* const heads[] = { "Enabled", "Name", "Roles", "Status", "Last check", "Context", "Max out", "Ping", "Key" };
    delete m_grid;   // deletes its children (and drops their mappings)
    m_rows.clear();
    m_grid = new TQGrid(9, TQt::Horizontal, m_scroll->viewport());
    m_grid->setSpacing(4);
    m_grid->setMargin(2);
    for (int c = 0; c < 9; c++) {
        TQLabel* l = new TQLabel(heads[c], m_grid);
        TQFont f = l->font();
        f.setBold(true);
        l->setFont(f);
        l->setMaximumHeight(20);
    }
    m_rows.resize(nrows);
    for (int r = 0; r < nrows; r++) {
        RowW& w = m_rows[r];
        w.enabled = new TQCheckBox(TQString::null, m_grid);
        w.name = new TQPushButton(m_grid);
        w.name->setFlat(true);
        w.name->setAutoDefault(false);
        w.name->setMaximumHeight(24);
        w.roles = new TQPushButton(m_grid);        // the drop-down field: roles text, click opens the class list
        w.roles->setMinimumWidth(140);
        w.roles->setMaximumHeight(24);
        w.status = new TQLabel(m_grid);
        w.lastcheck = new TQLabel(m_grid);
        w.context = new TQLabel(m_grid);
        w.maxout = new TQLabel(m_grid);
        w.ping = new TQPushButton("Ping", m_grid);
        w.key = new TQPushButton("Key", m_grid);
        w.ping->setAutoDefault(false);
        w.key->setAutoDefault(false);
        w.ping->setMaximumHeight(24);
        w.key->setMaximumHeight(24);
        m_enabledMap->setMapping(w.enabled, r);
        m_rolesMap->setMapping(w.roles, r);
        m_pingMap->setMapping(w.ping, r);
        m_keyMap->setMapping(w.key, r);
        m_selectMap->setMapping(w.name, r);
        connect(w.enabled, TQ_SIGNAL(toggled(bool)), m_enabledMap, TQ_SLOT(map()));
        connect(w.roles, TQ_SIGNAL(clicked()), m_rolesMap, TQ_SLOT(map()));
        connect(w.ping, TQ_SIGNAL(clicked()), m_pingMap, TQ_SLOT(map()));
        connect(w.key, TQ_SIGNAL(clicked()), m_keyMap, TQ_SLOT(map()));
        connect(w.name, TQ_SIGNAL(clicked()), m_selectMap, TQ_SLOT(map()));
    }
    m_scroll->addChild(m_grid);
    m_grid->show();
}

void KikoModelsPanel::showDialog(const kt_dialog* d)
{
    if (!d) return;
    TQString text;
    if (d->summary && d->summary[0]) text += u8(d->summary) + "\n\n";
    if (d->text && d->text[0]) text += u8(d->text) + "\n\n";
    if (d->ncols > 0 && d->nrows > 0) {
        for (int r = 0; r < d->nrows; r++) {
            for (int c = 0; c < d->ncols; c++) {
                const char* cell = d->cells ? d->cells[r * d->ncols + c] : 0;
                if (c > 0) text += " | ";
                text += u8(cell);
            }
            text += "\n";
        }
        text += "\n";
    }
    if (d->footer && d->footer[0]) text += u8(d->footer);
    if (text.isEmpty()) text = u8(d->title);
    TQMessageBox::information(this, u8(d->title ? d->title : "kiko"), text);
}

void KikoModelsPanel::showEdit(const kt_edit* e, int focus)
{
    const int nrows = kt_edit_nmodels(e), ncls = kt_edit_nclasses(e);
    const bool busy = kt_edit_busy(e) != 0;

    /* snapshot for the pop-up */
    m_classes.clear();
    for (int c = 0; c < ncls; c++) m_classes.push_back(u8(kt_edit_class_name(e, c)));
    m_has.assign(nrows, std::vector<char>(ncls, 0));
    m_primary.assign(nrows, -1);
    m_forms.assign(nrows, kt_model_form());
    for (int r = 0; r < nrows; r++)
        for (int c = 0; c < ncls; c++) {
            m_has[r][c] = kt_edit_has_role(e, r, c) ? 1 : 0;
            if (kt_edit_is_primary(e, r, c)) m_primary[r] = c;
        }
    for (int r = 0; r < nrows; r++) {
        if (kt_mf_from_edit(e, r, &m_forms[r]) != 0) kt_mf_new(&m_forms[r]);
    }
    m_backends.clear();
    {
        kt_mf_backend bbuf[64];
        int nb = kt_mf_backends(e, bbuf, 64);
        for (int i = 0; i < nb; i++) m_backends.push_back(bbuf[i]);
    }
    for (size_t i = 0; i < m_classC.size(); i++) free(m_classC[i]);
    m_classC.clear();
    for (int c = 0; c < ncls; c++) {
        const char* nm = kt_edit_class_name(e, c);
        m_classC.push_back(strdup(nm ? nm : ""));
    }
    if (m_selectedRow >= nrows) m_selectedRow = nrows - 1;

    TQString sig;
    for (int r = 0; r < nrows; r++) sig += u8(kt_edit_model_name(e, r)) + "\n";
    sig += "--\n";
    for (int c = 0; c < ncls; c++) sig += m_classes[c] + "\n";
    ++m_sync;
    if (sig != m_sig || !m_grid) {
        if (m_popup) m_popup->close();
        buildGrid(nrows);
        m_sig = sig;
    }
    for (int r = 0; r < nrows; r++) {
        RowW& w = m_rows[r];
        const bool pinging = kt_edit_pinging(e, r) != 0;
        w.enabled->setChecked(kt_edit_enabled(e, r) != 0);
        w.name->setText(u8(kt_edit_model_name(e, r)) + (kt_edit_row_dirty(e, r) ? TQString(" *") : TQString()));
        w.roles->setText(u8(kt_edit_roles_text(e, r)) + "   v");
        w.status->setText(u8(kt_edit_model_status(e, r)));
        { char lc[128]; kt_edit_last_check(e, r, lc, sizeof lc); w.lastcheck->setText(u8(lc)); }
        w.context->setText(u8(kt_edit_model_context(e, r)));
        w.maxout->setText(u8(kt_edit_model_maxout(e, r)));
        w.ping->setText(pinging ? "..." : "Ping");
        w.ping->setEnabled(!busy && !pinging);
        w.key->setEnabled(!busy);
    }
    --m_sync;
    if (m_popup && m_popup->isVisible() && m_popup->row() >= 0 && m_popup->row() < nrows)
        m_popup->sync(m_classes, m_has[m_popup->row()], m_primary[m_popup->row()]);   /* a refusal puts the box back */
    m_status->setText(u8(kt_edit_status(e)));
    m_scroll->setEnabled(!busy);
    m_save->setEnabled(!busy);
    m_cancel->setEnabled(!busy);
    m_refresh->setEnabled(!busy);
    if (m_pingall) m_pingall->setEnabled(!busy);
    if (m_newModel) m_newModel->setEnabled(!busy && m_events && m_events->on_model_save != 0);
    if (m_editModel) m_editModel->setEnabled(!busy && m_selectedRow >= 0 && m_events && m_events->on_model_save != 0);
    if (m_deleteModel) m_deleteModel->setEnabled(!busy && m_selectedRow >= 0 && m_events && m_events->on_model_delete != 0);
    updateSelectionUi();
    if (focus || !isVisible()) {
        show();
        raise();
        setActiveWindow();
    }
}

void KikoModelsPanel::onEnabledToggled(int row)
{
    if (m_sync || row < 0 || row >= (int)m_rows.size()) return;
    if (m_events && m_events->on_edit_enabled)
        m_events->on_edit_enabled(m_events->ctx, row, m_rows[row].enabled->isChecked() ? 1 : 0);
}

void KikoModelsPanel::roleToggled(int row, int cls, bool on)
{
    if (m_events && m_events->on_edit_role) m_events->on_edit_role(m_events->ctx, row, cls, on ? 1 : 0);
}

void KikoModelsPanel::onRolesClicked(int row)
{
    if (row < 0 || row >= (int)m_rows.size() || m_classes.empty()) return;
    if (m_popup) { m_popup->close(); m_popup = 0; }
    KikoRolesPopup* p = new KikoRolesPopup(this, row);
    p->sync(m_classes, m_has[row], m_primary[row]);
    TQPushButton* b = m_rows[row].roles;
    TQPoint at = b->mapToGlobal(TQPoint(0, b->height()));
    p->resize(b->width() > 220 ? b->width() : 220, (int)m_classes.size() * 22 + 8);
    p->move(at);
    m_popup = p;
    p->show();
}

void KikoModelsPanel::onPingRow(int row)
{
    if (m_events && m_events->on_edit_ping) m_events->on_edit_ping(m_events->ctx, row);
}

void KikoModelsPanel::onPingAll()
{
    if (m_events && m_events->on_edit_ping) m_events->on_edit_ping(m_events->ctx, -1);
}

void KikoModelsPanel::onKeyRow(int row)
{
    if (!m_events || !m_events->on_edit_key_ref) return;
    if (row < 0 || row >= (int)m_rows.size()) return;
    /* Simple prompt: ask for key ref (e.g. keystore:NAME or env:NAME). */
    TQDialog dlg(this, "kiko_key", true);
    dlg.setCaption("Set key reference");
    TQVBoxLayout lay(&dlg, 8);
    TQLabel lab("Key reference (e.g. keystore:my-key or env:MY_API_KEY). Leave empty to clear.", &dlg);
    lab.setTextFormat(TQt::PlainText);
    lay.addWidget(&lab);
    TQLineEdit edit(&dlg);
    lay.addWidget(&edit);
    TQHBoxLayout brow(&lay, 8);
    TQPushButton ok("OK", &dlg);
    TQPushButton cancel("Cancel", &dlg);
    ok.setAutoDefault(true);
    brow.addWidget(&ok);
    brow.addWidget(&cancel);
    brow.addStretch(1);
    TQObject::connect(&ok, TQ_SIGNAL(clicked()), &dlg, TQ_SLOT(accept()));
    TQObject::connect(&cancel, TQ_SIGNAL(clicked()), &dlg, TQ_SLOT(reject()));
    if (dlg.exec() == TQDialog::Accepted) {
        TQCString ref = edit.text().utf8();
        m_events->on_edit_key_ref(m_events->ctx, row, (const char*)ref);
    }
}

void KikoModelsPanel::onSave()
{
    if (m_events && m_events->on_edit_save) m_events->on_edit_save(m_events->ctx);
}

void KikoModelsPanel::onCancel()
{
    if (m_events && m_events->on_edit_cancel) m_events->on_edit_cancel(m_events->ctx);
}

void KikoModelsPanel::onRefresh()
{
    if (m_events && m_events->on_dialog_button) m_events->on_dialog_button(m_events->ctx, "models", "refresh");
}

void KikoModelsPanel::updateSelectionUi()
{
    for (int r = 0; r < (int)m_rows.size(); r++) {
        if (!m_rows[r].name) continue;
        TQFont f = m_rows[r].name->font();
        f.setBold(r == m_selectedRow);
        m_rows[r].name->setFont(f);
    }
    if (m_editModel) m_editModel->setEnabled(m_selectedRow >= 0 && m_selectedRow < (int)m_rows.size());
    if (m_deleteModel) m_deleteModel->setEnabled(m_selectedRow >= 0 && m_selectedRow < (int)m_rows.size());
}

void KikoModelsPanel::onSelectRow(int row)
{
    if (row < 0 || row >= (int)m_rows.size()) return;
    m_selectedRow = row;
    updateSelectionUi();
}

void KikoModelsPanel::onNewModel()
{
    if (!m_events || !m_events->on_model_save) {
        TQMessageBox::information(this, "kiko", "This tray cannot add models.");
        return;
    }
    kt_model_form f;
    kt_mf_new(&f);
    if (m_modelDlg) { m_modelDlg->close(); m_modelDlg = 0; }
    const char** cls = (const char**)(m_classC.empty() ? 0 : &m_classC[0]);
    KikoModelDialog* dlg = new KikoModelDialog(&f, m_backends.empty() ? 0 : &m_backends[0], (int)m_backends.size(),
                                               cls, (int)m_classC.size(), m_events, this);
    m_modelDlg = dlg;
    dlg->show();
}

void KikoModelsPanel::onEditModel()
{
    if (m_selectedRow < 0 || m_selectedRow >= (int)m_forms.size()) {
        TQMessageBox::information(this, "kiko", "Select a model first (click its name), then Edit.");
        return;
    }
    if (!m_events || !m_events->on_model_save) {
        TQMessageBox::information(this, "kiko", "This tray cannot edit models.");
        return;
    }
    if (m_modelDlg) { m_modelDlg->close(); m_modelDlg = 0; }
    const char** cls = (const char**)(m_classC.empty() ? 0 : &m_classC[0]);
    KikoModelDialog* dlg = new KikoModelDialog(&m_forms[m_selectedRow], m_backends.empty() ? 0 : &m_backends[0], (int)m_backends.size(),
                                               cls, (int)m_classC.size(), m_events, this);
    m_modelDlg = dlg;
    dlg->show();
}

void KikoModelsPanel::onDeleteModel()
{
    if (m_selectedRow < 0 || m_selectedRow >= (int)m_forms.size()) {
        TQMessageBox::information(this, "kiko", "Select a model first (click its name), then Delete.");
        return;
    }
    if (!m_events || !m_events->on_model_delete) {
        TQMessageBox::information(this, "kiko", "This tray cannot delete models.");
        return;
    }
    const char* name = m_forms[m_selectedRow].orig[0] ? m_forms[m_selectedRow].orig : m_forms[m_selectedRow].alias;
    TQString qname = u8(name);
    int r = TQMessageBox::warning(this, "kiko - Delete model",
                                  TQString("Delete the model \"") + qname + "\"?",
                                  TQMessageBox::Yes, TQMessageBox::No);
    if (r == TQMessageBox::Yes) {
        m_events->on_model_delete(m_events->ctx, name, 0);
    }
}

void KikoModelsPanel::modelDone(const kt_model_result* r)
{
    if (!r) return;
    if (r->kind == KT_MR_DELETE) {
        if (!r->ok) {
            if (r->code && strcmp(r->code, "last_of_role") == 0) {
                int ans = TQMessageBox::warning(this, "kiko - Delete model",
                    TQString(u8(r->message ? r->message : "This is the last model of a role.")) + "\n\nDelete anyway?",
                    TQMessageBox::Yes, TQMessageBox::No);
                if (ans == TQMessageBox::Yes && m_selectedRow >= 0 && m_selectedRow < (int)m_forms.size()) {
                    const char* name = m_forms[m_selectedRow].orig[0] ? m_forms[m_selectedRow].orig : m_forms[m_selectedRow].alias;
                    m_events->on_model_delete(m_events->ctx, name, 1);
                }
                return;
            }
            TQMessageBox::warning(this, "kiko", u8(r->message ? r->message : "Delete failed."));
        } else {
            m_status->setText(u8(r->message ? r->message : "Model deleted."));
            m_selectedRow = -1;
        }
        return;
    }
    if (m_modelDlg) m_modelDlg->onResult(r);
}
