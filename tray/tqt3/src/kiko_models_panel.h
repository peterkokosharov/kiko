// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
// LLM: claude-sonnet-5-5
/*
 * kiko-tqt3 "Edit models" window.  Rendering only: the rules (dirty state, at least one role, primary, save plan,
 * put-back after a partial failure), the management-API calls, the polling merge and the token handling all live in
 * the shared C core (tray/common: kt_edit.c, kt_presenter.c).  This class is the TQt3 kt_view for that core: a window
 * with one row per model - an Enabled TQCheckBox, the name, a Roles button that opens a pop-up list of ALL classes
 * (a TQCheckListItem each, several can be ticked; it closes on a click outside, Esc or Enter) - plus a status line
 * and the buttons Save changes / Cancel / Refresh.
 *
 * UNVERIFIED: written without a TQt3/TDE toolchain (compiled in CI / at home).
 */

#ifndef KIKO_MODELS_PANEL_H
#define KIKO_MODELS_PANEL_H

extern "C" {
#include "kt_edit.h"
#include "kt_presenter.h"
#include "kt_view.h"
}

#include <tdemacros.h>
#include <tqwidget.h>
#include <tqlistview.h>
#include <tqstring.h>
#include <tqguardedptr.h>
#include <vector>
#include "kt_model_form.h" 

class TQGrid;
class TQLabel;
class TQPushButton;
class TQCheckBox;
class TQScrollView;
class TQSignalMapper;
class KikoModelsPanel;

/* The drop-down list of all classes of one model.  A top-level pop-up: TQt closes it on a click outside. */
class KikoRolesPopup : public TQListView
{
public:
    KikoRolesPopup(KikoModelsPanel* owner, int row);
    /* checks[c] = class c ticked, primary = index of the primary class (-1 none); no events are sent */
    void sync(const std::vector<TQString>& classes, const std::vector<char>& checks, int primary);
    void itemToggled(int cls, bool on);     // from the items
    bool syncing() const { return m_sync; }
    int row() const { return m_row; }

protected:
    void keyPressEvent(TQKeyEvent* e);       // Enter / Esc close the list

private:
    KikoModelsPanel* m_owner;
    int m_row;
    bool m_sync;
};

class KikoModelDialog;

class TDE_EXPORT KikoModelsPanel : public TQWidget
{
    TQ_OBJECT

public:
    KikoModelsPanel(int port, const TQString& token, TQWidget* parent = 0);
    ~KikoModelsPanel();

    void openEditor();                                     // menu "Edit models..."

    /* kt_view bridge (used by the static callbacks in the .cpp) */
    void showEdit(const kt_edit* e, int focus);            // UI thread
    void showDialog(const kt_dialog* d);                   // UI thread
    void postToUi(kt_ui_fn fn, void* arg);                 // ANY thread
    void bindEvents(const kt_events* e) { m_events = e; }
    void roleToggled(int row, int cls, bool on);           // from KikoRolesPopup
    void modelDone(const kt_model_result* r);              // UI thread

protected:
    void customEvent(TQCustomEvent* e);                    // posted functions run here
    void closeEvent(TQCloseEvent* e);

private slots:
    void onEnabledToggled(int row);
    void onRolesClicked(int row);
    void onPingRow(int row);
    void onKeyRow(int row);
    void onPingAll();
    void onSave();
    void onCancel();
    void onRefresh();
    void onNewModel();
    void onEditModel();
    void onDeleteModel();
    void onSelectRow(int row);

private:
    struct RowW {
        TQCheckBox* enabled;
        TQPushButton* name;
        TQPushButton* roles;
        TQLabel* status;
        TQLabel* lastcheck;
        TQLabel* context;
        TQLabel* maxout;
        TQPushButton* ping;
        TQPushButton* key;
    };

    void buildGrid(int nrows);
    void startPresenter();
    void updateSelectionUi();

    int m_port;
    TQString m_token;
    kt_presenter* m_presenter;
    const kt_events* m_events;

    TQLabel* m_status;
    TQScrollView* m_scroll;
    TQGrid* m_grid;
    TQPushButton* m_save;
    TQPushButton* m_cancel;
    TQPushButton* m_refresh;
    TQPushButton* m_pingall;
    TQPushButton* m_newModel;
    TQPushButton* m_editModel;
    TQPushButton* m_deleteModel;
    TQSignalMapper* m_enabledMap;
    TQSignalMapper* m_rolesMap;
    TQSignalMapper* m_pingMap;
    TQSignalMapper* m_keyMap;
    TQSignalMapper* m_selectMap;
    std::vector<RowW> m_rows;
    TQString m_sig;
    int m_sync;

    /* snapshot of the last showEdit (the kt_edit pointer is only valid during that call) */
    std::vector<TQString> m_classes;
    std::vector<std::vector<char> > m_has;     // [row][class]
    std::vector<int> m_primary;                // [row]
    std::vector<kt_model_form> m_forms;
    std::vector<kt_mf_backend> m_backends;
    std::vector<char*> m_classC;
    int m_selectedRow;
    TQGuardedPtr<KikoRolesPopup> m_popup;
    TQGuardedPtr<KikoModelDialog> m_modelDlg;
};

#endif
