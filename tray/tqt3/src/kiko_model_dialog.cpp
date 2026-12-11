// SPDX-License-Identifier: MIT
#include "kiko_model_dialog.h"

#include <tqlayout.h>
#include <tqlabel.h>
#include <tqlineedit.h>
#include <tqcombobox.h>
#include <tqcheckbox.h>
#include <tqpushbutton.h>
#include <tqscrollview.h>
#include <tqframe.h>
#include <tqvbox.h>
#include <tqhbox.h>
#include <tqgroupbox.h>
#include <string.h>
#include <stdio.h>

static TQString u8(const char* s) { return TQString::fromUtf8(s ? s : ""); }

KikoModelDialog::KikoModelDialog(const kt_model_form* form,
                                 const kt_mf_backend* backends, int nbackends,
                                 const char* const* classes, int nclasses,
                                 const kt_events* events,
                                 TQWidget* parent)
    : TQDialog(parent, "kiko_model_dialog", false),
      m_events(events), m_isEdit(false), m_busy(false)
{
    memset(&m_before, 0, sizeof(m_before));
    if (form) { m_before = *form; m_isEdit = form->orig[0] != '\0'; }
    for (int i = 0; i < nbackends; i++) m_backends.push_back(backends[i]);
    if (m_backends.empty() && form && form->backend[0]) {
        kt_mf_backend b; memset(&b, 0, sizeof(b));
        strncpy(b.name, form->backend, sizeof(b.name)-1);
        strncpy(b.profile, form->profile, sizeof(b.profile)-1);
        m_backends.push_back(b);
    }
    for (int i = 0; i < nclasses; i++) m_classes.push_back(u8(classes && classes[i] ? classes[i] : ""));
    setCaption(m_isEdit ? "kiko - Edit model" : "kiko - Add model");
    buildUi();
    fill(form);
    if (m_backends.empty()) setMsg("kiko listed no backends (an older kiko?): the model cannot be saved here.", true);
    keyRefresh();
    resize(620, 520);
}

void KikoModelDialog::buildUi()
{
    TQVBoxLayout* root = new TQVBoxLayout(this, 8, 6);

    TQGridLayout* grid = new TQGridLayout(root, 7, 2, 6);
    int row = 0;
    grid->addWidget(new TQLabel("Name (alias):", this), row, 0);
    m_alias = new TQLineEdit(this); grid->addWidget(m_alias, row++, 1);

    grid->addWidget(new TQLabel("Upstream model id:", this), row, 0);
    m_upstream = new TQLineEdit(this); grid->addWidget(m_upstream, row++, 1);

    grid->addWidget(new TQLabel("Backend:", this), row, 0);
    m_backend = new TQComboBox(this);
    for (size_t i = 0; i < m_backends.size(); i++) m_backend->insertItem(u8(m_backends[i].name));
    grid->addWidget(m_backend, row++, 1);

    grid->addWidget(new TQLabel("Key NAME:", this), row, 0);
    m_key = new TQLineEdit(this); grid->addWidget(m_key, row++, 1);

    grid->addWidget(new TQLabel("Key status:", this), row, 0);
    m_keyState = new TQLabel("", this);
    m_keyState->setTextFormat(TQt::PlainText);
    grid->addWidget(m_keyState, row++, 1);

    grid->addWidget(new TQLabel("Context window:", this), row, 0);
    m_ctx = new TQLineEdit(this); grid->addWidget(m_ctx, row++, 1);

    grid->addWidget(new TQLabel("Max output:", this), row, 0);
    m_maxout = new TQLineEdit(this); grid->addWidget(m_maxout, row++, 1);

    root->addWidget(new TQLabel("Roles (select one or more):", this));
    TQScrollView* sv = new TQScrollView(this);
    sv->setResizePolicy(TQScrollView::AutoOneFit);
    m_rolesBox = new TQVBox(sv->viewport());
    sv->addChild(m_rolesBox);
    for (size_t i = 0; i < m_classes.size(); i++) {
        TQCheckBox* cb = new TQCheckBox(m_classes[i], m_rolesBox);
        m_roleChecks.push_back(cb);
    }
    sv->setMinimumHeight(120);
    root->addWidget(sv);

    m_enabled = new TQCheckBox("Enabled", this);
    root->addWidget(m_enabled);
    m_pingAfter = new TQCheckBox("Ping after save", this);
    m_pingAfter->setChecked(true);
    root->addWidget(m_pingAfter);

    m_msg = new TQLabel("", this);
    m_msg->setTextFormat(TQt::PlainText);
    root->addWidget(m_msg);

    TQHBoxLayout* btns = new TQHBoxLayout(root, 6);
    btns->addStretch(1);
    m_cancel = new TQPushButton("Cancel", this);
    m_save = new TQPushButton("Save", this);
    btns->addWidget(m_cancel);
    btns->addWidget(m_save);

    connect(m_cancel, TQ_SIGNAL(clicked()), this, TQ_SLOT(onCancel()));
    connect(m_save, TQ_SIGNAL(clicked()), this, TQ_SLOT(onSave()));
    connect(m_backend, TQ_SIGNAL(activated(int)), this, TQ_SLOT(onBackendChanged(int)));
    connect(m_key, TQ_SIGNAL(textChanged(const TQString&)), this, TQ_SLOT(onKeyChanged(const TQString&)));
}

void KikoModelDialog::fill(const kt_model_form* form)
{
    if (!form) return;
    m_alias->setText(u8(form->alias));
    m_upstream->setText(u8(form->upstream));
    m_ctx->setText(u8(form->context));
    m_maxout->setText(u8(form->maxout));
    m_key->setText(u8(form->key_name));
    m_enabled->setChecked(form->enabled != 0);
    m_pingAfter->setChecked(form->ping != 0);

    int bi = 0;
    for (size_t i = 0; i < m_backends.size(); i++) {
        if (form->backend[0] && strcmp(m_backends[i].name, form->backend) == 0) { bi = (int)i; break; }
        if (form->profile[0] && strcmp(m_backends[i].profile, form->profile) == 0) { bi = (int)i; }
    }
    if (!m_backends.empty()) m_backend->setCurrentItem(bi);

    char primary[64]; kt_mf_primary(form, primary, sizeof(primary));
    for (size_t i = 0; i < m_roleChecks.size(); i++) {
        TQCString name = m_classes[i].utf8();
        int on = kt_mf_has_role(form, (const char*)name) ? 1 : 0;
        m_roleChecks[i]->setChecked(on != 0);
        // mark primary in text
        if (primary[0] && strcmp(primary, (const char*)name) == 0)
            m_roleChecks[i]->setText(m_classes[i] + " (primary)");
        else
            m_roleChecks[i]->setText(m_classes[i]);
    }
}

const kt_mf_backend* KikoModelDialog::chosenBackend() const
{
    int i = m_backend ? m_backend->currentItem() : -1;
    if (i >= 0 && i < (int)m_backends.size()) return &m_backends[i];
    return 0;
}

void KikoModelDialog::readForm(kt_model_form* f)
{
    memset(f, 0, sizeof(*f));
    if (m_isEdit) strncpy(f->orig, m_before.orig, sizeof(f->orig)-1);
    TQCString a = m_alias->text().utf8(); strncpy(f->alias, (const char*)a, sizeof(f->alias)-1);
    TQCString u = m_upstream->text().utf8(); strncpy(f->upstream, (const char*)u, sizeof(f->upstream)-1);
    TQCString k = m_key->text().utf8(); strncpy(f->key_name, (const char*)k, sizeof(f->key_name)-1);
    TQCString cx = m_ctx->text().utf8(); strncpy(f->context, (const char*)cx, sizeof(f->context)-1);
    TQCString mo = m_maxout->text().utf8(); strncpy(f->maxout, (const char*)mo, sizeof(f->maxout)-1);
    f->enabled = m_enabled->isChecked() ? 1 : 0;
    f->ping = m_pingAfter->isChecked() ? 1 : 0;
    const kt_mf_backend* b = chosenBackend();
    if (b) {
        strncpy(f->backend, b->name, sizeof(f->backend)-1);
        strncpy(f->profile, b->profile, sizeof(f->profile)-1);
    } else {
        strncpy(f->backend, m_before.backend, sizeof(f->backend)-1);
        strncpy(f->profile, m_before.profile, sizeof(f->profile)-1);
    }
    /* roles: use kt_mf_set_roles; keep previous primary when still ticked */
    /* kt_mf_set_roles picks primary as old primary when still ticked, else first ticked in class order */
    /* so we need to pass current form roles as "before" context via f->roles = before.roles */
    strncpy(f->roles, m_before.roles, sizeof(f->roles)-1);
    std::vector<unsigned char> ticks(m_roleChecks.size(), 0);
    std::vector<const char*> names(m_roleChecks.size(), 0);
    std::vector<TQCString> hold;
    hold.reserve(m_roleChecks.size());
    for (size_t i = 0; i < m_roleChecks.size(); i++) {
        hold.push_back(m_classes[i].utf8());
        names[i] = (const char*)hold[i];
        ticks[i] = m_roleChecks[i]->isChecked() ? 1 : 0;
    }
    if (!names.empty())
        kt_mf_set_roles(f, &names[0], &ticks[0], (int)names.size());
}

void KikoModelDialog::setMsg(const TQString& text, bool bad)
{
    m_msg->setText(text);
    m_msg->setPaletteForegroundColor(bad ? TQColor(185, 28, 28) : TQColor(55, 65, 81));
}

void KikoModelDialog::setKeyState(const TQString& text, bool bad, bool good)
{
    m_keyState->setText(text);
    m_keyState->setPaletteForegroundColor(bad ? TQColor(185, 28, 28) : (good ? TQColor(21, 128, 61) : TQColor(55, 65, 81)));
}

void KikoModelDialog::onBackendChanged(int) { keyRefresh(); }
void KikoModelDialog::onKeyChanged(const TQString&) { keyRefresh(); }

void KikoModelDialog::keyRefresh()
{
    kt_model_form f; memset(&f, 0, sizeof(f));
    readForm(&f);
    const kt_mf_backend* b = chosenBackend();
    char ref[112], line[400];

    if (!f.key_name[0]) {
        m_asked = "";
        if (!b) { setKeyState("Choose a backend first.", false, false); return; }
        if (!b->key_name[0]) { setKeyState("Empty: the backend needs no key.", false, false); return; }
        snprintf(line, sizeof(line), "Empty: the backend's own key %s is used (%s).", b->key_name,
                 b->key_present ? "found" : "not found - add it in the keyring");
        setKeyState(u8(line), !b->key_present, b->key_present != 0);
        return;
    }
    if (kt_mf_check_key_name(f.key_name, line, sizeof(line)) != 0) {
        m_asked = "";
        setKeyState(u8(line), true, false);
        return;
    }
    kt_mf_key_ref(&f, ref, sizeof(ref));
    if (m_asked == TQString::fromUtf8(ref)) return;
    m_asked = TQString::fromUtf8(ref);
    setKeyState("checking...", false, false);
    if (m_events && m_events->on_model_key_check)
        m_events->on_model_key_check(m_events->ctx, ref);
}

void KikoModelDialog::keyAnswer(const kt_model_result* r)
{
    if (!r || !r->key_ref) return;
    if (m_asked != TQString::fromUtf8(r->key_ref)) return;
    if (!r->ok) {
        setKeyState(TQString("Could not check the key: ") + u8(r->message ? r->message : "?"), false, false);
    } else if (r->key_present) {
        setKeyState("Key found.", false, true);
    } else {
        setKeyState("No key stored under this name.", true, false);
    }
}

void KikoModelDialog::onSave()
{
    if (m_busy) return;
    kt_model_form now; readForm(&now);
    /* keep ping-after-save preference in the form? core uses form fields; ping is handled by presenter via save flow */
    /* the common presenter save takes (now, before). ping-after-save is not in form; GTK stores it separately.
     * In common core, save always enables/pings as defined by kt_mops_save/kt_presenter. We'll pass forms. */
    char err[256];
    if (kt_mf_validate(&now, NULL, err, sizeof(err)) != 0) { setMsg(u8(err), true); return; }
    if (!m_events || !m_events->on_model_save) { setMsg("This tray cannot save models.", true); return; }
    m_busy = true;
    m_save->setEnabled(false);
    setMsg("Saving...", false);
    m_events->on_model_save(m_events->ctx, &now, m_isEdit ? &m_before : NULL);
}

void KikoModelDialog::onCancel()
{
    reject();
}

void KikoModelDialog::onResult(const kt_model_result* r)
{
    if (!r) return;
    if (r->kind == KT_MR_KEY) { keyAnswer(r); return; }
    if (r->kind != KT_MR_SAVE) return;
    m_busy = false;
    m_save->setEnabled(true);
    if (r->ok) { accept(); return; }
    setMsg(u8(r->message ? r->message : "Not saved."), true);
}
