// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
// LLM: Nemotron 3 Ultra, claude-sonnet-5-5
/*
 * kiko TDE Panel Applet
 */

#include "kiko_applet.h"
#include "kiko_log_panel.h"
#include "kiko_models_panel.h"
#include <tdeconfig.h>
#include <tdeglobal.h>
#include <tdelocale.h>
#include <tdemessagebox.h>
#include <tdefiledialog.h>
#include <kstandarddirs.h>
#include <tqlayout.h>
#include <tqtooltip.h>
#include <tqcursor.h>
#include <kiconloader.h>
#include <tdeapplication.h>
#include <kdebug.h>
#include <tqfile.h>
#include <tqdialog.h>
#include <tqtextedit.h>
#include <tqvbox.h>
#include <tqpushbutton.h>
#include <tqtable.h>
#include <tqheader.h>
#include <stdlib.h>
#include <unistd.h>
#include <string.h>
#include <stdio.h>

extern "C" {
#include "kt_http.h"
#include "kt_json.h"
#include "kt_mask.h"
#include "cJSON.h"
}

extern "C" {
    KPanelApplet* init(TQWidget* parent, const TQValueList<TQVariant>& args) {
        TQString configFile;
        if (args.count() > 0) {
            configFile = args[0].toString();
        }
        return new KikoApplet(configFile, parent);
    }
}

// tdeinit entry point - required for TDE panel applets (must be outside extern "C" for visibility)
extern "C" TDE_EXPORT void tdeinit_kiko_applet() {
    // Empty - presence is what matters for tdeinit loading mechanism
}

KikoApplet::KikoApplet(const TQString& configFile, TQWidget* parent)
    : KPanelApplet(configFile, KPanelApplet::Normal, 0, parent, "kiko_applet")
    , m_process(new KikoProcess(this))
    , m_menu(new TQPopupMenu(this))
    , m_tooltipTimer(new TQTimer(this))
    , m_iconLabel(new TQLabel(this))
    , m_logPanel(nullptr)
    , m_port(4000)
{
    // Load config
    setupConfig();

    // Load icons from TDE icon system (null-safe: iconLoader may be 0 before TDE app is ready)
    TDEIconLoader* iconLoader = TDEGlobal::iconLoader();
    if (iconLoader) {
        m_iconRunning   = iconLoader->loadIconSet("Kiko_running", TDEIcon::Panel);
        m_iconStopped   = iconLoader->loadIconSet("Kiko_stopped", TDEIcon::Panel);
        m_iconError     = iconLoader->loadIconSet("Kiko_error", TDEIcon::Panel);
        m_iconStarting  = iconLoader->loadIconSet("Kiko_idle", TDEIcon::Panel);
    }
    m_iconIdle = m_iconStopped;  // fallback

    // Fallback: if theme icons not found or iconLoader is null, try loading from installed path
    if (m_iconRunning.isNull()) {
        TQString iconDir;
        if (TDEGlobal::dirs()) {
            iconDir = TDEGlobal::dirs()->findResource("icon", "hicolor/22x22/apps/");
        }
        if (!iconDir.isEmpty()) {
            m_iconRunning   = TQIconSet(TQPixmap(iconDir + "Kiko_running.png"));
            m_iconStopped   = TQIconSet(TQPixmap(iconDir + "Kiko_stopped.png"));
            m_iconError     = TQIconSet(TQPixmap(iconDir + "Kiko_error.png"));
            m_iconStarting  = TQIconSet(TQPixmap(iconDir + "Kiko_idle.png"));
            m_iconIdle      = m_iconStopped;
            kdDebug() << "Loaded icons from: " << iconDir << endl;
        } else {
            kdDebug() << "Icon directory not found in resource system" << endl;
        }
    } else {
        kdDebug() << "Loaded icons from theme system" << endl;
    }

    // UI setup - in Qt3, layout is auto-set when created with parent
    TQHBoxLayout* layout = new TQHBoxLayout(this);
    layout->setMargin(0);
    layout->setSpacing(0);
    layout->addWidget(m_iconLabel);
    if (m_iconLabel && !m_iconStopped.isNull()) {
        m_iconLabel->setPixmap(m_iconStopped.pixmap(TQIconSet::Small, TQIconSet::Normal));
    }
    // No setLayout() needed in Qt3 - parent constructor sets it

    // Process signals - use unscoped enum name as MOC expects
    connect(m_process, TQ_SIGNAL(stateChanged(int)), this, TQ_SLOT(onProcessStateChanged(int)));
    connect(m_process, TQ_SIGNAL(outputReceived(const TQString&)), this, TQ_SLOT(onProcessOutput(const TQString&)));
    connect(m_process, TQ_SIGNAL(errorOccurred(const TQString&)), this, TQ_SLOT(onProcessError(const TQString&)));

    // Tooltip update timer
    connect(m_tooltipTimer, TQ_SIGNAL(timeout()), this, TQ_SLOT(updateTooltip()));
    m_tooltipTimer->start(5000);

    // Context menu
    createMenu();
    setCustomMenu(m_menu);

    // Apply config to process
    m_process->setConfigPath(m_configPath);
    m_process->setPort(m_port);
    m_process->setKikoBinary(m_binaryPath);
    m_process->setServiceName("kiko-lite");

    // Initial state
    updateIcon();
    updateTooltip();

    kdDebug() << "kiko Applet constructed" << endl;
}

KikoApplet::~KikoApplet() {
    delete m_modelsPanel;   // stops the core's poll thread
    m_modelsPanel = nullptr;
    if (m_process->state() != KikoProcess::Stopped) {
        m_process->stop();
    }
}

int KikoApplet::widthForHeight(int h) {
    return h;  // square applet
}

int KikoApplet::heightForWidth(int w) {
    return w;
}

void KikoApplet::mousePressEvent(TQMouseEvent* e) {
    if (e->button() == TQMouseEvent::RightButton) {
        m_menu->exec(e->globalPos());
        e->accept();
    } else {
        KPanelApplet::mousePressEvent(e);
    }
}

void KikoApplet::createMenu() {
    m_menu->clear();

    m_menu->insertItem(i18n("Start"), this, TQ_SLOT(onStart()));
    m_menu->insertItem(i18n("Stop"), this, TQ_SLOT(onStop()));
    m_menu->insertItem(i18n("Restart"), this, TQ_SLOT(onRestart()));
    m_menu->insertItem(i18n("Kill"), this, TQ_SLOT(onKill()));
    m_menu->insertSeparator();
    m_menu->insertItem(i18n("Status"), this, TQ_SLOT(onStatus()));
    m_menu->insertItem(i18n("Show Logs"), this, TQ_SLOT(onShowLogs()));
    m_menu->insertItem(i18n("Edit models..."), this, TQ_SLOT(onEditModels()));
    m_menu->insertItem(i18n("Model classes"), this, TQ_SLOT(onClasses()));
    m_menu->insertItem(i18n("Keys"), this, TQ_SLOT(onKeys()));
    m_menu->insertItem(i18n("Costs"), this, TQ_SLOT(onCosts()));
    m_menu->insertItem(i18n("Settings"), this, TQ_SLOT(onSettings()));
    m_menu->insertItem(i18n("Export / Import / Doctor"), this, TQ_SLOT(onExchange()));
    m_menu->insertSeparator();
    m_menu->insertItem(i18n("About"), this, TQ_SLOT(onAbout()));
    m_menu->insertItem(i18n("Configure..."), this, TQ_SLOT(configure()));
    // No "Quit" - applets shouldn't kill the panel
}

void KikoApplet::setupConfig() {
    TDEConfig* config = TDEGlobal::config();
    config->setGroup("KikoApplet");

    m_configPath = config->readPathEntry("ConfigPath", "");
    m_binaryPath = config->readEntry("BinaryPath", "kiko");
    m_port = config->readNumEntry("Port", 4000);

    // Default config path if empty
    if (m_configPath.isEmpty()) {
        TQString home = getenv("HOME");
        m_configPath = home + "/Documents/config-kiko.yaml";
    }
}

/* The management token: env KIKO_API_TOKEN, else the first line of ~/.kiko/api-token (never logged or shown). */
static TQString readApiToken() {
    const char* env = getenv("KIKO_API_TOKEN");
    if (env && env[0]) return TQString::fromUtf8(env);
    const char* home = getenv("HOME");
    if (!home) return TQString::null;
    TQFile f(TQString::fromUtf8(home) + "/.kiko/api-token");
    if (!f.open(IO_ReadOnly)) return TQString::null;
    TQString line;
    f.readLine(line, 256);
    return line.stripWhiteSpace();
}

static void showTextDialog(const TQString& title, const TQString& text, TQWidget* parent) {
    TQDialog* dlg = new TQDialog(parent, "kiko_info", false);
    dlg->setCaption(title);
    TQVBoxLayout* lay = new TQVBoxLayout(dlg, 8);
    TQTextEdit* te = new TQTextEdit(dlg);
    te->setReadOnly(true);
    te->setTextFormat(TQt::PlainText);
    te->setWrapPolicy(TQTextEdit::AtWordOrDocumentBoundary);
    te->setText(text);
    lay->addWidget(te);
    TQPushButton* btn = new TQPushButton(i18n("Close"), dlg);
    dlg->connect(btn, TQ_SIGNAL(clicked()), dlg, TQ_SLOT(accept()));
    lay->addWidget(btn);
    dlg->resize(700, 500);
    dlg->show();
}

static TQString fetchApiBody(int port, const char* path, int* outStatus = 0) {
    kt_http_resp resp;
    memset(&resp, 0, sizeof(resp));
    TQString token = readApiToken();
    char bearerBuf[512];
    const char* bearer = 0;
    if (!token.isEmpty()) {
        strncpy(bearerBuf, (const char*)token.utf8(), sizeof(bearerBuf) - 1);
        bearerBuf[sizeof(bearerBuf) - 1] = 0;
        bearer = bearerBuf;
    }
    int rc = kt_http_request("GET", port, path, bearer, 0, 5000, &resp);
    TQString out;
    if (rc != KT_HTTP_OK) {
        if (outStatus) *outStatus = 0;
        out = TQString("Request failed (rc=") + TQString::number(rc) + "). Is kiko running on port " + TQString::number(port) + "?";
    } else {
        if (outStatus) *outStatus = resp.status;
        out = TQString::fromUtf8(resp.body ? resp.body : "");
    }
    kt_http_resp_free(&resp);
    return out;
}

static TQString fetchApiText(int port, const char* path) {
    int status = 0;
    TQString body = fetchApiBody(port, path, &status);
    if (status == 0) return body;
    return TQString("HTTP ") + TQString::number(status) + "\n\n" + body;
}

void KikoApplet::onStatus() {
    showTextDialog(i18n("kiko Status"), fetchApiText(m_port, "/kiko/v1/status"), this);
}

void KikoApplet::onClasses() {
    int status = 0;
    TQString body = fetchApiBody(m_port, "/kiko/v1/classes", &status);
    cJSON *root = cJSON_Parse(body.utf8());
    cJSON *arr = 0;
    if (root) {
        arr = cJSON_IsArray(root) ? root : cJSON_GetObjectItem(root, "classes");
    }
    if (arr && cJSON_IsArray(arr)) {
        int n = cJSON_GetArraySize(arr);
        TQDialog* dlg = new TQDialog(this, "kiko_classes", false);
        dlg->setCaption(i18n("kiko Model Classes"));
        TQVBoxLayout* lay = new TQVBoxLayout(dlg, 8);
        TQTable* table = new TQTable(n, 3, dlg);
        table->horizontalHeader()->setLabel(0, "Name");
        table->horizontalHeader()->setLabel(1, "Keyword");
        table->horizontalHeader()->setLabel(2, "Role");
        table->setColumnReadOnly(0, true);
        table->setColumnReadOnly(1, true);
        table->setColumnReadOnly(2, true);
        table->setSelectionMode(TQTable::NoSelection);
        table->setFocusStyle(TQTable::FollowStyle);
        for (int i = 0; i < n; i++) {
            cJSON *it = cJSON_GetArrayItem(arr, i);
            cJSON *name = cJSON_GetObjectItem(it, "name");
            cJSON *kw = cJSON_GetObjectItem(it, "keyword");
            cJSON *role = cJSON_GetObjectItem(it, "role");
            table->setText(i, 0, (name && cJSON_IsString(name)) ? name->valuestring : "");
            table->setText(i, 1, (kw && cJSON_IsString(kw)) ? kw->valuestring : "");
            table->setText(i, 2, (role && cJSON_IsString(role)) ? role->valuestring : "");
        }
        table->setColumnWidth(0, 180);
        table->setColumnWidth(1, 160);
        table->setColumnWidth(2, 420);
        lay->addWidget(table);
        TQPushButton* btn = new TQPushButton(i18n("Close"), dlg);
        dlg->connect(btn, TQ_SIGNAL(clicked()), dlg, TQ_SLOT(accept()));
        lay->addWidget(btn);
        dlg->resize(820, 520);
        dlg->show();
        cJSON_Delete(root);
        return;
    }
    if (root) cJSON_Delete(root);
    showTextDialog(i18n("kiko Model Classes"), (status ? (TQString("HTTP ") + TQString::number(status) + "\n\n" + body) : body), this);
}

void KikoApplet::onKeys() {
    int status = 0;
    TQString body = fetchApiBody(m_port, "/kiko/v1/keys", &status);
    cJSON *root = cJSON_Parse(body.utf8());
    cJSON *arr = 0;
    if (root) arr = cJSON_IsArray(root) ? root : cJSON_GetObjectItem(root, "keys");
    if (arr && cJSON_IsArray(arr)) {
        int n = cJSON_GetArraySize(arr);
        TQDialog* dlg = new TQDialog(this, "kiko_keys", false);
        dlg->setCaption(i18n("kiko - Keys"));
        TQVBoxLayout* lay = new TQVBoxLayout(dlg, 8);
        TQLabel* summary = new TQLabel("Key values are never fetched or shown; only whether each key exists.", dlg);
        summary->setTextFormat(TQt::PlainText);
        lay->addWidget(summary);
        TQTable* table = new TQTable(n, 2, dlg);
        table->horizontalHeader()->setLabel(0, "Key");
        table->horizontalHeader()->setLabel(1, "Status");
        table->setColumnReadOnly(0, true);
        table->setColumnReadOnly(1, true);
        table->setSelectionMode(TQTable::NoSelection);
        for (int i = 0; i < n; i++) {
            cJSON *it = cJSON_GetArrayItem(arr, i);
            cJSON *name = cJSON_GetObjectItem(it, "name");
            cJSON *present = cJSON_GetObjectItem(it, "present");
            char label[96];
            kt_mask_key_label(label, sizeof label, (name && cJSON_IsString(name)) ? name->valuestring : "");
            table->setText(i, 0, label);
            table->setText(i, 1, kt_mask_status_word(present && cJSON_IsTrue(present)) ? kt_mask_status_word(1) : kt_mask_status_word(0));
        }
        table->setColumnWidth(0, 260);
        table->setColumnWidth(1, 120);
        lay->addWidget(table);
        TQPushButton* btn = new TQPushButton(i18n("Close"), dlg);
        dlg->connect(btn, TQ_SIGNAL(clicked()), dlg, TQ_SLOT(accept()));
        lay->addWidget(btn);
        dlg->resize(460, 520);
        dlg->show();
        cJSON_Delete(root);
        return;
    }
    if (root) cJSON_Delete(root);
    showTextDialog(i18n("kiko - Keys"), (status ? (TQString("HTTP ") + TQString::number(status) + "\n\n" + body) : body), this);
}

void KikoApplet::onCosts() {
    int status = 0;
    TQString body = fetchApiBody(m_port, "/kiko/v1/costs?days=30", &status);
    cJSON *root = cJSON_Parse(body.utf8());
    if (root && cJSON_IsObject(root)) {
        cJSON *arr = cJSON_GetObjectItem(root, "per_model");
        int n = (arr && cJSON_IsArray(arr)) ? cJSON_GetArraySize(arr) : 0;
        TQDialog* dlg = new TQDialog(this, "kiko_costs", false);
        dlg->setCaption(i18n("kiko - Costs"));
        TQVBoxLayout* lay = new TQVBoxLayout(dlg, 8);
        char summary[256];
        cJSON *cap = cJSON_GetObjectItem(root, "cap_usd");
        char capbuf[64];
        if (cap && cJSON_IsNumber(cap)) snprintf(capbuf, sizeof capbuf, ", monthly cap $%.2f", cap->valuedouble);
        else snprintf(capbuf, sizeof capbuf, ", no cap set");
        cJSON *today = cJSON_GetObjectItem(root, "today_usd");
        cJSON *days = cJSON_GetObjectItem(root, "days");
        cJSON *period = cJSON_GetObjectItem(root, "period_usd");
        snprintf(summary, sizeof summary, "Today $%.4f; last %.0f days $%.4f%s",
                 (today && cJSON_IsNumber(today)) ? today->valuedouble : 0.0,
                 (days && cJSON_IsNumber(days)) ? days->valuedouble : 30.0,
                 (period && cJSON_IsNumber(period)) ? period->valuedouble : 0.0,
                 capbuf);
        TQLabel* sumLabel = new TQLabel(summary, dlg);
        sumLabel->setTextFormat(TQt::PlainText);
        lay->addWidget(sumLabel);
        TQTable* table = new TQTable(n, 4, dlg);
        table->horizontalHeader()->setLabel(0, "Model");
        table->horizontalHeader()->setLabel(1, "USD");
        table->horizontalHeader()->setLabel(2, "Tokens in");
        table->horizontalHeader()->setLabel(3, "Tokens out");
        table->setColumnReadOnly(0, true);
        table->setColumnReadOnly(1, true);
        table->setColumnReadOnly(2, true);
        table->setColumnReadOnly(3, true);
        table->setSelectionMode(TQTable::NoSelection);
        for (int i = 0; i < n; i++) {
            cJSON *it = cJSON_GetArrayItem(arr, i);
            cJSON *model = cJSON_GetObjectItem(it, "model");
            cJSON *usd = cJSON_GetObjectItem(it, "usd");
            cJSON *tin = cJSON_GetObjectItem(it, "tokens_in");
            cJSON *tout = cJSON_GetObjectItem(it, "tokens_out");
            char usdBuf[32], tinBuf[32], toutBuf[32];
            snprintf(usdBuf, sizeof usdBuf, "%.4f", (usd && cJSON_IsNumber(usd)) ? usd->valuedouble : 0.0);
            snprintf(tinBuf, sizeof tinBuf, "%.0f", (tin && cJSON_IsNumber(tin)) ? tin->valuedouble : 0.0);
            snprintf(toutBuf, sizeof toutBuf, "%.0f", (tout && cJSON_IsNumber(tout)) ? tout->valuedouble : 0.0);
            table->setText(i, 0, (model && cJSON_IsString(model)) ? model->valuestring : "?");
            table->setText(i, 1, usdBuf);
            table->setText(i, 2, tinBuf);
            table->setText(i, 3, toutBuf);
        }
        table->setColumnWidth(0, 260);
        table->setColumnWidth(1, 90);
        table->setColumnWidth(2, 100);
        table->setColumnWidth(3, 100);
        lay->addWidget(table);
        TQPushButton* btn = new TQPushButton(i18n("Close"), dlg);
        dlg->connect(btn, TQ_SIGNAL(clicked()), dlg, TQ_SLOT(accept()));
        lay->addWidget(btn);
        dlg->resize(700, 520);
        dlg->show();
        cJSON_Delete(root);
        return;
    }
    if (root) cJSON_Delete(root);
    showTextDialog(i18n("kiko - Costs"), (status ? (TQString("HTTP ") + TQString::number(status) + "\n\n" + body) : body), this);
}

void KikoApplet::onSettings() {
    TQString token = readApiToken();
    TQString text;
    text += "kiko address: http://127.0.0.1:" + TQString::number(m_port) + "\n";
    text += "Poll interval: 5000 ms\n";
    text += "Start command: systemctl --user start " + m_process->serviceName() + "\n";
    text += "API token: ";
    text += token.isEmpty() ? "not set" : "env KIKO_API_TOKEN or ~/.kiko/api-token";
    text += " (the token itself is never shown)\n";
    text += "\nSettings are read at start-up from the environment (KIKO_PORT, KIKO_API_TOKEN,\n";
    text += "KIKO_TRAY_COMMAND on Windows).  Editing here is not available yet.\n";
    showTextDialog(i18n("kiko - Settings"), text, this);
}

void KikoApplet::onExchange() {
    showTextDialog(i18n("kiko Export / Import / Doctor"),
        TQString("Export/Import/Doctor UI is not yet ported to TQt3.\n\n")
        + "You can use the GTK tray or the web UI for this feature.\n\n"
        + "Endpoints:\n  GET  /kiko/v1/export?fmt=yaml\n  POST /kiko/v1/import?fmt=yaml\n  POST /kiko/v1/doctor",
        this);
}

void KikoApplet::onAbout() {
    const char* home = getenv("HOME");
    TQString dbPath = home ? (TQString::fromUtf8(home) + "/.kiko/kiko.db") : "~/.kiko/kiko.db";
    showTextDialog(i18n("About kiko"),
        TQString("kiko TDE tray applet\n\n")
        + "Gateway port: " + TQString::number(m_port) + "\n"
        + "DB: " + dbPath + "\n\n"
        + "kiko is a local AI gateway/proxy.\n"
        + "https://github.com/peterkokosharov/kiko",
        this);
}

void KikoApplet::onEditModels() {
    if (!m_modelsPanel) {
        m_modelsPanel = new KikoModelsPanel(m_port, readApiToken(), 0);
    }
    m_modelsPanel->openEditor();
}

void KikoApplet::configure() {
    // Simple config dialog using KMessageBox + KFileDialog
    TQString newConfig = KFileDialog::getOpenFileName(
        m_configPath, "*.yaml", this,
        i18n("Select kiko Config File")
    );

    if (!newConfig.isEmpty()) {
        m_configPath = newConfig;
        m_process->setConfigPath(m_configPath);

        TDEConfig* config = TDEGlobal::config();
        config->setGroup("KikoApplet");
        config->writePathEntry("ConfigPath", m_configPath);
        config->sync();
    }
}

TQString KikoApplet::configFilePath() const {
    return m_configPath;
}

void KikoApplet::onStart() {
    if (m_process->state() == KikoProcess::Stopped) {
        m_process->start();
    }
}

void KikoApplet::onStop() {
    if (m_process->state() != KikoProcess::Stopped &&
        m_process->state() != KikoProcess::Stopping) {
        m_process->stop();
    }
}

void KikoApplet::onRestart() {
    m_process->restart();
}

void KikoApplet::onKill() {
    m_process->killProcess();
}

void KikoApplet::onShowLogs() {
    if (!m_logPanel) {
        m_logPanel = new KikoLogPanel(0, m_configPath.isEmpty() ? "~/.kiko/kiko.db" : m_configPath);
        m_logPanel->setCaption(i18n("kiko Proxy Logs"));
        m_logPanel->resize(800, 500);
    }
    m_logPanel->refresh();
    m_logPanel->show();
    m_logPanel->raise();
}

void KikoApplet::onProcessStateChanged(int state) {
    KikoProcess::State s = static_cast<KikoProcess::State>(state);
    updateIcon();
    updateTooltip();

    // Update menu item enabled states
    bool isRunning = (s == KikoProcess::Running);
    bool isStopped = (s == KikoProcess::Stopped);
    bool isBusy = (s == KikoProcess::Starting || s == KikoProcess::Stopping);

    m_menu->setItemEnabled(0, !isRunning && !isBusy);  // Start
    m_menu->setItemEnabled(1, isRunning && !isBusy);   // Stop
    m_menu->setItemEnabled(2, isRunning && !isBusy);   // Restart
}

void KikoApplet::onProcessOutput(const TQString& line) {
    kdDebug() << "kiko:" << line << endl;
    m_logBuffer.append(line);
    // Keep buffer reasonable size
    if (m_logBuffer.count() > 1000) {
        m_logBuffer.pop_front();
    }
}

void KikoApplet::onProcessError(const TQString& msg) {
    KMessageBox::error(this, msg, i18n("kiko Error"));
}

void KikoApplet::updateIcon() {
    if (!m_iconLabel) {
        return;
    }
    TQPixmap pix;
    switch (m_process->state()) {
        case KikoProcess::Running:
            if (!m_iconRunning.isNull()) {
                pix = m_iconRunning.pixmap(TQIconSet::Small, TQIconSet::Normal);
            }
            break;
        case KikoProcess::Starting:
            if (!m_iconStarting.isNull()) {
                pix = m_iconStarting.pixmap(TQIconSet::Small, TQIconSet::Normal);
            }
            break;
        case KikoProcess::Error:
            if (!m_iconError.isNull()) {
                pix = m_iconError.pixmap(TQIconSet::Small, TQIconSet::Normal);
            }
            break;
        case KikoProcess::Stopping:
            if (!m_iconIdle.isNull()) {
                pix = m_iconIdle.pixmap(TQIconSet::Small, TQIconSet::Normal);
            }
            break;
        default:
            if (!m_iconStopped.isNull()) {
                pix = m_iconStopped.pixmap(TQIconSet::Small, TQIconSet::Normal);
            }
            break;
    }
    m_iconLabel->setPixmap(pix);
}

void KikoApplet::updateTooltip() {
    TQString tooltip;
    switch (m_process->state()) {
        case KikoProcess::Running:
            tooltip = i18n("kiko Proxy: Running on port %1").arg(m_port);
            break;
        case KikoProcess::Starting:
            tooltip = i18n("kiko Proxy: Starting...");
            break;
        case KikoProcess::Stopping:
            tooltip = i18n("kiko Proxy: Stopping...");
            break;
        case KikoProcess::Error:
            tooltip = i18n("kiko Proxy: Error");
            break;
        default:
            tooltip = i18n("kiko Proxy: Stopped");
            break;
    }
    TQToolTip::add(this, tooltip);
}