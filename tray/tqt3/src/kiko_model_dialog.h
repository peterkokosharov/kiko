// SPDX-License-Identifier: MIT
#ifndef KIKO_MODEL_DIALOG_H
#define KIKO_MODEL_DIALOG_H

extern "C" {
#include "kt_model_form.h"
#include "kt_model_ops.h"
#include "kt_presenter.h"
}

#include <tqdialog.h>
#include <tqstring.h>
#include <vector>

class TQLineEdit;
class TQComboBox;
class TQCheckBox;
class TQLabel;
class TQPushButton;
class TQVBox;
class KikoModelDialog : public TQDialog
{
    TQ_OBJECT
public:
    KikoModelDialog(const kt_model_form* form,
                    const kt_mf_backend* backends, int nbackends,
                    const char* const* classes, int nclasses,
                    const kt_events* events,
                    TQWidget* parent = 0);
    void onResult(const kt_model_result* r);

private slots:
    void onSave();
    void onCancel();
    void onBackendChanged(int);
    void onKeyChanged(const TQString&);

private:
    void buildUi();
    void fill(const kt_model_form* form);
    void readForm(kt_model_form* f);
    void setMsg(const TQString& text, bool bad);
    void setKeyState(const TQString& text, bool bad, bool good);
    void keyRefresh();
    void keyAnswer(const kt_model_result* r);
    const kt_mf_backend* chosenBackend() const;

    const kt_events* m_events;
    kt_model_form m_before;
    std::vector<kt_mf_backend> m_backends;
    std::vector<TQString> m_classes;
    std::vector<TQCheckBox*> m_roleChecks;
    bool m_isEdit;
    bool m_busy;
    TQString m_asked;

    TQLineEdit* m_alias;
    TQLineEdit* m_upstream;
    TQComboBox* m_backend;
    TQLineEdit* m_key;
    TQLabel* m_keyState;
    TQLineEdit* m_ctx;
    TQLineEdit* m_maxout;
    TQCheckBox* m_enabled;
    TQCheckBox* m_pingAfter;
    TQLabel* m_msg;
    TQPushButton* m_save;
    TQPushButton* m_cancel;
    TQWidget* m_rolesBox;
};
#endif
