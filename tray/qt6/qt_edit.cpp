/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 *
 * qt_edit.cpp - the Qt Widgets "Edit models" window (Qt6, Qt5 as fallback): a QTableWidget with one row per model.
 * Enabled = a QCheckBox, Roles = a QToolButton (instant popup) showing the selected roles as text; its QMenu holds
 * ONE QWidgetAction with a QCheckBox per class, so the menu stays open while several are ticked, closes on a click
 * outside or Esc (QMenu does that itself) and on Enter (a small event filter).  All rules live in the common core
 * (kt_edit.c); this file only renders the kt_edit getters and reports clicks through kt_events.
 * No Q_OBJECT classes (no moc step).  UNVERIFIED: written without a Qt toolchain (compiled in CI / at home).
 */
#include <QApplication>
#include <QCheckBox>
#include <QEvent>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QKeyEvent>
#include <QLabel>
#include <QMenu>
#include <QPushButton>
#include <QStringList>
#include <QTableWidget>
#include <QToolButton>
#include <QVBoxLayout>
#include <QVector>
#include <QWidget>
#include <QWidgetAction>

#include "qt_internal.h"

namespace {

enum { COL_ENABLED = 0, COL_NAME, COL_ROLES, COL_STATUS, COL_CONTEXT, COL_MAXOUT, COL_COUNT };

/* Enter closes the roles menu (QMenu closes on Esc and on a click outside by itself).  No Q_OBJECT needed. */
class EnterCloses : public QObject {
public:
    explicit EnterCloses(QMenu *menu) : QObject(menu), m_menu(menu) {}
    bool eventFilter(QObject *obj, QEvent *ev) override
    {
        if (ev->type() == QEvent::KeyPress) {
            const int k = static_cast<QKeyEvent *>(ev)->key();
            if (k == Qt::Key_Return || k == Qt::Key_Enter) { m_menu->close(); return true; }
        }
        return QObject::eventFilter(obj, ev);
    }
private:
    QMenu *m_menu;
};

struct Row {
    QCheckBox *enabled = nullptr;
    QToolButton *roles = nullptr;
    QMenu *menu = nullptr;
    QVector<QCheckBox *> checks;
};

const kt_events *g_events = nullptr;
QWidget *g_win = nullptr;
QLabel *g_status = nullptr;
QTableWidget *g_table = nullptr;
QPushButton *g_save = nullptr, *g_cancel = nullptr, *g_refresh = nullptr;
QVector<Row> g_rows;
QString g_sig;
int g_sync = 0;   /* > 0 while we set widgets ourselves: no events */

QString s(const char *utf8) { return QString::fromUtf8(utf8 ? utf8 : ""); }

QString signature(const kt_edit *e)
{
    QString sig;
    for (int i = 0; i < kt_edit_nmodels(e); i++) sig += s(kt_edit_model_name(e, i)) + QLatin1Char('\n');
    sig += QStringLiteral("--\n");
    for (int c = 0; c < kt_edit_nclasses(e); c++) sig += s(kt_edit_class_name(e, c)) + QLatin1Char('\n');
    return sig;
}

void build_rows(const kt_edit *e)
{
    const int nrows = kt_edit_nmodels(e), ncls = kt_edit_nclasses(e);
    g_rows.clear();
    g_rows.resize(nrows);
    g_table->clearContents();
    g_table->setRowCount(nrows);
    for (int r = 0; r < nrows; r++) {
        Row &row = g_rows[r];
        /* Enabled: a check box in the cell (centred by a small container) */
        QWidget *holder = new QWidget(g_table);
        QHBoxLayout *hl = new QHBoxLayout(holder);
        hl->setContentsMargins(8, 0, 0, 0);
        row.enabled = new QCheckBox(holder);
        hl->addWidget(row.enabled);
        hl->addStretch(1);
        QObject::connect(row.enabled, &QCheckBox::toggled, g_table, [r](bool on) {
            if (g_sync == 0 && g_events && g_events->on_edit_enabled) g_events->on_edit_enabled(g_events->ctx, r, on ? 1 : 0);
        });
        g_table->setCellWidget(r, COL_ENABLED, holder);

        /* Roles: a drop-down field; its menu lists ALL classes with a check box each */
        row.roles = new QToolButton(g_table);
        row.roles->setPopupMode(QToolButton::InstantPopup);
        row.roles->setToolButtonStyle(Qt::ToolButtonTextOnly);
        row.roles->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
        row.menu = new QMenu(row.roles);
        row.menu->installEventFilter(new EnterCloses(row.menu));
        QWidget *panel = new QWidget(row.menu);
        QVBoxLayout *vl = new QVBoxLayout(panel);
        vl->setContentsMargins(8, 6, 8, 6);
        vl->setSpacing(2);
        for (int c = 0; c < ncls; c++) {
            QCheckBox *cb = new QCheckBox(s(kt_edit_class_name(e, c)), panel);
            QObject::connect(cb, &QCheckBox::toggled, g_table, [r, c](bool on) {
                if (g_sync == 0 && g_events && g_events->on_edit_role) g_events->on_edit_role(g_events->ctx, r, c, on ? 1 : 0);
            });
            vl->addWidget(cb);
            row.checks.push_back(cb);
        }
        QWidgetAction *wa = new QWidgetAction(row.menu);   /* a widget in a menu: clicking it does not close the menu */
        wa->setDefaultWidget(panel);
        row.menu->addAction(wa);
        row.roles->setMenu(row.menu);
        g_table->setCellWidget(r, COL_ROLES, row.roles);
        for (int col : { COL_NAME, COL_STATUS, COL_CONTEXT, COL_MAXOUT }) {
            QTableWidgetItem *it = new QTableWidgetItem();
            it->setFlags(Qt::ItemIsEnabled);
            g_table->setItem(r, col, it);
        }
    }
}

void on_destroyed_window()
{
    g_win = nullptr;
    g_status = nullptr;
    g_table = nullptr;
    g_save = g_cancel = g_refresh = nullptr;
    g_rows.clear();
    g_sig.clear();
    if (g_events && g_events->on_edit_closed) g_events->on_edit_closed(g_events->ctx);
}

void create_window()
{
    g_win = new QWidget();   /* a plain window: Enter must not trigger a default button */
    g_win->setAttribute(Qt::WA_DeleteOnClose);
    g_win->setWindowTitle(QStringLiteral("kiko - Edit models"));
    g_win->resize(860, 460);
    QObject::connect(g_win, &QObject::destroyed, qApp, []() { on_destroyed_window(); });
    QVBoxLayout *box = new QVBoxLayout(g_win);

    g_status = new QLabel(g_win);
    g_status->setTextInteractionFlags(Qt::TextSelectableByMouse);
    box->addWidget(g_status);

    g_table = new QTableWidget(0, COL_COUNT, g_win);
    g_table->setHorizontalHeaderLabels(QStringList() << QStringLiteral("Enabled") << QStringLiteral("Name")
                                                     << QStringLiteral("Roles") << QStringLiteral("Status")
                                                     << QStringLiteral("Context") << QStringLiteral("Max out"));
    g_table->setSelectionMode(QAbstractItemView::NoSelection);
    g_table->setEditTriggers(QAbstractItemView::NoEditTriggers);
    g_table->verticalHeader()->setVisible(false);
    g_table->horizontalHeader()->setSectionResizeMode(COL_ROLES, QHeaderView::Stretch);
    g_table->horizontalHeader()->setSectionResizeMode(COL_NAME, QHeaderView::ResizeToContents);
    g_table->setColumnWidth(COL_ENABLED, 80);
    box->addWidget(g_table, 1);

    QHBoxLayout *row = new QHBoxLayout();
    g_save = new QPushButton(QStringLiteral("Save changes"), g_win);
    g_cancel = new QPushButton(QStringLiteral("Cancel"), g_win);
    g_refresh = new QPushButton(QStringLiteral("Refresh"), g_win);
    g_save->setAutoDefault(false);
    g_cancel->setAutoDefault(false);
    g_refresh->setAutoDefault(false);
    QObject::connect(g_save, &QPushButton::clicked, g_win, []() {
        if (g_events && g_events->on_edit_save) g_events->on_edit_save(g_events->ctx);
    });
    QObject::connect(g_cancel, &QPushButton::clicked, g_win, []() {
        if (g_events && g_events->on_edit_cancel) g_events->on_edit_cancel(g_events->ctx);
    });
    QObject::connect(g_refresh, &QPushButton::clicked, g_win, []() {
        if (g_events && g_events->on_dialog_button) g_events->on_dialog_button(g_events->ctx, "models", "refresh");
    });
    row->addWidget(g_save);
    row->addWidget(g_cancel);
    row->addWidget(g_refresh);
    row->addStretch(1);
    box->addLayout(row);
}

}  // namespace

void qt_edit_set_events(const kt_events *events) { g_events = events; }

void qt_edit_show(const kt_edit *e, int focus)
{
    bool created = false;
    if (!g_win) { create_window(); created = true; }
    const QString sig = signature(e);
    ++g_sync;
    if (sig != g_sig) {
        build_rows(e);
        g_sig = sig;
    }
    const bool busy = kt_edit_busy(e) != 0;
    for (int r = 0; r < g_rows.size(); r++) {
        Row &row = g_rows[r];
        row.enabled->setChecked(kt_edit_enabled(e, r) != 0);
        g_table->item(r, COL_NAME)->setText(s(kt_edit_model_name(e, r)) + (kt_edit_row_dirty(e, r) ? QStringLiteral(" *") : QString()));
        g_table->item(r, COL_STATUS)->setText(s(kt_edit_model_status(e, r)));
        g_table->item(r, COL_CONTEXT)->setText(s(kt_edit_model_context(e, r)));
        g_table->item(r, COL_MAXOUT)->setText(s(kt_edit_model_maxout(e, r)));
        row.roles->setText(s(kt_edit_roles_text(e, r)));
        for (int c = 0; c < row.checks.size(); c++) {
            row.checks[c]->setChecked(kt_edit_has_role(e, r, c) != 0);
            row.checks[c]->setText(s(kt_edit_class_name(e, c)) + (kt_edit_is_primary(e, r, c) ? QStringLiteral("  (primary)") : QString()));
        }
    }
    --g_sync;
    g_status->setText(s(kt_edit_status(e)));
    g_table->setEnabled(!busy);
    g_save->setEnabled(!busy);
    g_cancel->setEnabled(!busy);
    g_refresh->setEnabled(!busy);
    if (created || focus) {
        g_win->show();
        g_win->raise();
        g_win->activateWindow();
    }
}

void qt_edit_close()
{
    if (g_win) { QWidget *w = g_win; delete w; }   /* the destroyed handler resets the state */
}
