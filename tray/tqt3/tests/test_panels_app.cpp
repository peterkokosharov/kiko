// SPDX-License-Identifier: MIT
/*
 * kiko-tqt3 panels manual test app
 * Shows each panel/dialog in a tab and uses the live gateway/db.
 */

#include <tqapplication.h>
#include <tqmainwindow.h>
#include <tqtabwidget.h>
#include <tqvbox.h>
#include <tqhbox.h>
#include <tqpushbutton.h>
#include <tqtextedit.h>
#include <tqtable.h>
#include <tqheader.h>
#include <tqlabel.h>
#include <tqfile.h>
#include <tqpixmap.h>
#include <tqtimer.h>
#include <tqdir.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>

#include "../src/kiko_models_panel.h"
#include "../src/kiko_log_panel.h"

extern "C" {
#include "kt_http.h"
#include "kt_mask.h"
#include "cJSON.h"
}

static TQString readToken() {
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

static TQString fetchBody(int port, const char* path, int* outStatus = 0) {
    kt_http_resp resp; memset(&resp, 0, sizeof(resp));
    TQString token = readToken();
    char bearerBuf[512]; const char* bearer = 0;
    if (!token.isEmpty()) { strncpy(bearerBuf, (const char*)token.utf8(), sizeof(bearerBuf)-1); bearerBuf[sizeof(bearerBuf)-1]=0; bearer=bearerBuf; }
    int rc = kt_http_request("GET", port, path, bearer, 0, 5000, &resp);
    TQString out;
    if (rc != KT_HTTP_OK) { if (outStatus) *outStatus = 0; out = TQString("Request failed (rc=") + TQString::number(rc) + ")"; }
    else { if (outStatus) *outStatus = resp.status; out = TQString::fromUtf8(resp.body ? resp.body : ""); }
    kt_http_resp_free(&resp);
    return out;
}

static TQWidget* makeTextPage(const TQString& initial) {
    TQWidget* w = new TQWidget();
    TQVBoxLayout* lay = new TQVBoxLayout(w, 6);
    TQTextEdit* te = new TQTextEdit(w);
    te->setReadOnly(true);
    te->setText(initial);
    lay->addWidget(te);
    w->setName(initial.left(8)); // not used
    return w;
}


static TQTable* makeTablePage(TQWidget* page, int cols) {
    TQVBoxLayout* lay = new TQVBoxLayout(page, 6);
    TQTable* t = new TQTable(0, cols, page);
    lay->addWidget(t);
    return t;
}

class PanelsApp : public TQMainWindow {
    TQ_OBJECT
public:
    PanelsApp(int port, const TQString& dbPath, const TQString& shotDir = TQString())
        : TQMainWindow(), m_port(port), m_shotDir(shotDir), m_shotIndex(0) {
        setCaption("kiko-tqt3 Panels Test");
        resize(1100, 700);
        m_tabs = new TQTabWidget(this);
        setCentralWidget(m_tabs);

        // Status
        m_statusPage = new TQWidget(m_tabs);
        { TQVBoxLayout* l=new TQVBoxLayout(m_statusPage,6); m_statusText=new TQTextEdit(m_statusPage); m_statusText->setReadOnly(true); m_statusText->setTextFormat(TQt::PlainText); l->addWidget(m_statusText);
          TQPushButton* b=new TQPushButton("Refresh", m_statusPage); l->addWidget(b); connect(b,TQ_SIGNAL(clicked()),this,TQ_SLOT(refreshStatus())); }
        m_tabs->addTab(m_statusPage, "Status");

        // Classes
        m_classesPage = new TQWidget(m_tabs);
        { TQVBoxLayout* l=new TQVBoxLayout(m_classesPage,6); m_classesTable=new TQTable(0,3,m_classesPage);
          m_classesTable->horizontalHeader()->setLabel(0,"Name"); m_classesTable->horizontalHeader()->setLabel(1,"Keyword"); m_classesTable->horizontalHeader()->setLabel(2,"Role");
          l->addWidget(m_classesTable); TQPushButton* b=new TQPushButton("Refresh", m_classesPage); l->addWidget(b); connect(b,TQ_SIGNAL(clicked()),this,TQ_SLOT(refreshClasses())); }
        m_tabs->addTab(m_classesPage, "Model classes");

        // Keys
        m_keysPage = new TQWidget(m_tabs);
        { TQVBoxLayout* l=new TQVBoxLayout(m_keysPage,6); TQLabel* s=new TQLabel("Key values are never fetched or shown; only whether each key exists.", m_keysPage); l->addWidget(s);
          m_keysTable=new TQTable(0,2,m_keysPage); m_keysTable->horizontalHeader()->setLabel(0,"Key"); m_keysTable->horizontalHeader()->setLabel(1,"Status"); l->addWidget(m_keysTable);
          TQPushButton* b=new TQPushButton("Refresh", m_keysPage); l->addWidget(b); connect(b,TQ_SIGNAL(clicked()),this,TQ_SLOT(refreshKeys())); }
        m_tabs->addTab(m_keysPage, "Keys");

        // Costs
        m_costsPage = new TQWidget(m_tabs);
        { TQVBoxLayout* l=new TQVBoxLayout(m_costsPage,6); m_costsSummary=new TQLabel("", m_costsPage); l->addWidget(m_costsSummary);
          m_costsTable=new TQTable(0,4,m_costsPage); m_costsTable->horizontalHeader()->setLabel(0,"Model"); m_costsTable->horizontalHeader()->setLabel(1,"USD"); m_costsTable->horizontalHeader()->setLabel(2,"Tokens in"); m_costsTable->horizontalHeader()->setLabel(3,"Tokens out"); l->addWidget(m_costsTable);
          TQPushButton* b=new TQPushButton("Refresh", m_costsPage); l->addWidget(b); connect(b,TQ_SIGNAL(clicked()),this,TQ_SLOT(refreshCosts())); }
        m_tabs->addTab(m_costsPage, "Costs");

        // Settings
        m_settingsPage = new TQWidget(m_tabs);
        { TQVBoxLayout* l=new TQVBoxLayout(m_settingsPage,6); m_settingsText=new TQTextEdit(m_settingsPage); m_settingsText->setReadOnly(true); m_settingsText->setTextFormat(TQt::PlainText); l->addWidget(m_settingsText); }
        m_tabs->addTab(m_settingsPage, "Settings");

        // About
        m_aboutPage = new TQWidget(m_tabs);
        { TQVBoxLayout* l=new TQVBoxLayout(m_aboutPage,6); m_aboutText=new TQTextEdit(m_aboutPage); m_aboutText->setReadOnly(true); m_aboutText->setTextFormat(TQt::PlainText); l->addWidget(m_aboutText); }
        m_tabs->addTab(m_aboutPage, "About");

        // Edit models panel
        m_models = new KikoModelsPanel(port, readToken(), m_tabs);
        m_tabs->addTab(m_models, "Edit models");

        // Logs panel
        m_logs = new KikoLogPanel(m_tabs, dbPath.utf8());
        m_tabs->addTab(m_logs, "Logs");

        loadStatic();
        refreshStatus();
        refreshClasses();
        refreshKeys();
        refreshCosts();
        m_models->openEditor();

        if (!m_shotDir.isEmpty()) {
            TQDir().mkdir(m_shotDir);
            TQTimer::singleShot(1500, this, TQ_SLOT(takeNextScreenshot()));
        }
    }

private slots:
    void refreshStatus() {
        int st=0; TQString body = fetchBody(m_port, "/kiko/v1/status", &st);
        TQString out = "HTTP " + TQString::number(st) + "\n\n" + body;
        // also try /health
        int hst=0; TQString h = fetchBody(m_port, "/health", &hst);
        out += "\n\n/health (HTTP " + TQString::number(hst) + ")\n" + h;
        m_statusText->setText(out);
    }
    void refreshClasses() {
        int st=0; TQString body = fetchBody(m_port, "/kiko/v1/classes", &st);
        cJSON* root=cJSON_Parse(body.utf8()); cJSON* arr=root?(cJSON_IsArray(root)?root:cJSON_GetObjectItem(root,"classes")):0;
        if(arr&&cJSON_IsArray(arr)){ int n=cJSON_GetArraySize(arr); m_classesTable->setNumRows(n);
            for(int i=0;i<n;i++){ cJSON* it=cJSON_GetArrayItem(arr,i);
                cJSON* a=cJSON_GetObjectItem(it,"name"); cJSON* b=cJSON_GetObjectItem(it,"keyword"); cJSON* c=cJSON_GetObjectItem(it,"role");
                m_classesTable->setText(i,0,a&&cJSON_IsString(a)?a->valuestring:"");
                m_classesTable->setText(i,1,b&&cJSON_IsString(b)?b->valuestring:"");
                m_classesTable->setText(i,2,c&&cJSON_IsString(c)?c->valuestring:""); }
            m_classesTable->setColumnWidth(0,180); m_classesTable->setColumnWidth(1,160); m_classesTable->setColumnWidth(2,500);
        } else { m_classesTable->setNumRows(0); }
        if(root) cJSON_Delete(root);
    }
    void refreshKeys() {
        int st=0; TQString body = fetchBody(m_port, "/kiko/v1/keys", &st);
        cJSON* root=cJSON_Parse(body.utf8()); cJSON* arr=root?(cJSON_IsArray(root)?root:cJSON_GetObjectItem(root,"keys")):0;
        if(arr&&cJSON_IsArray(arr)){ int n=cJSON_GetArraySize(arr); m_keysTable->setNumRows(n);
            for(int i=0;i<n;i++){ cJSON* it=cJSON_GetArrayItem(arr,i); cJSON* name=cJSON_GetObjectItem(it,"name"); cJSON* present=cJSON_GetObjectItem(it,"present");
                char label[96]; kt_mask_key_label(label,sizeof label,(name&&cJSON_IsString(name))?name->valuestring:"");
                m_keysTable->setText(i,0,label); m_keysTable->setText(i,1,kt_mask_status_word(present&&cJSON_IsTrue(present)?1:0)); }
            m_keysTable->setColumnWidth(0,260); m_keysTable->setColumnWidth(1,120);
        } else { m_keysTable->setNumRows(0); }
        if(root) cJSON_Delete(root);
    }
    void refreshCosts() {
        int st=0; TQString body = fetchBody(m_port, "/kiko/v1/costs?days=30", &st);
        cJSON* root=cJSON_Parse(body.utf8());
        if(root && cJSON_IsObject(root)){
            cJSON *arr=cJSON_GetObjectItem(root,"per_model"); int n=(arr&&cJSON_IsArray(arr))?cJSON_GetArraySize(arr):0;
            char summary[256]; cJSON *cap=cJSON_GetObjectItem(root,"cap_usd"); char capbuf[64];
            if(cap&&cJSON_IsNumber(cap)) snprintf(capbuf,sizeof capbuf,", monthly cap $%.2f",cap->valuedouble); else snprintf(capbuf,sizeof capbuf,", no cap set");
            cJSON *today=cJSON_GetObjectItem(root,"today_usd"); cJSON *days=cJSON_GetObjectItem(root,"days"); cJSON *period=cJSON_GetObjectItem(root,"period_usd");
            snprintf(summary,sizeof summary,"Today $%.4f; last %.0f days $%.4f%s",(today&&cJSON_IsNumber(today))?today->valuedouble:0.0,(days&&cJSON_IsNumber(days))?days->valuedouble:30.0,(period&&cJSON_IsNumber(period))?period->valuedouble:0.0,capbuf);
            m_costsSummary->setText(summary);
            m_costsTable->setNumRows(n);
            for(int i=0;i<n;i++){ cJSON* it=cJSON_GetArrayItem(arr,i); cJSON* model=cJSON_GetObjectItem(it,"model"); cJSON* usd=cJSON_GetObjectItem(it,"usd"); cJSON* tin=cJSON_GetObjectItem(it,"tokens_in"); cJSON* tout=cJSON_GetObjectItem(it,"tokens_out");
                char usdBuf[32], tinBuf[32], toutBuf[32];
                snprintf(usdBuf,sizeof usdBuf,"%.4f",(usd&&cJSON_IsNumber(usd))?usd->valuedouble:0.0);
                snprintf(tinBuf,sizeof tinBuf,"%.0f",(tin&&cJSON_IsNumber(tin))?tin->valuedouble:0.0);
                snprintf(toutBuf,sizeof toutBuf,"%.0f",(tout&&cJSON_IsNumber(tout))?tout->valuedouble:0.0);
                m_costsTable->setText(i,0,(model&&cJSON_IsString(model))?model->valuestring:"?");
                m_costsTable->setText(i,1,usdBuf); m_costsTable->setText(i,2,tinBuf); m_costsTable->setText(i,3,toutBuf);
            }
            m_costsTable->setColumnWidth(0,260); m_costsTable->setColumnWidth(1,90); m_costsTable->setColumnWidth(2,100); m_costsTable->setColumnWidth(3,100);
        } else { m_costsSummary->setText("Failed to load costs"); m_costsTable->setNumRows(0); }
        if(root) cJSON_Delete(root);
    }

    void takeNextScreenshot() {
        if (m_shotIndex >= m_tabs->count()) {
            TQApplication::exit(0);
            return;
        }
        m_tabs->setCurrentPage(m_shotIndex);
        TQString name = m_tabs->label(m_shotIndex);
        name.replace(" ", "_");
        name.replace("/", "_");
        TQString path = m_shotDir + "/" + TQString::number(m_shotIndex+1).rightJustify(2,'0') + "_" + name + ".png";
        TQPixmap pm = TQPixmap::grabWidget(this);
        pm.save(path, "PNG");
        fprintf(stderr, "saved %s\n", (const char*)path.utf8());
        m_shotIndex++;
        TQTimer::singleShot(800, this, TQ_SLOT(takeNextScreenshot()));
    }

private:
    void loadStatic() {
        TQString token = readToken();
        TQString s;
        s += "kiko address: http://127.0.0.1:" + TQString::number(m_port) + "\n";
        s += "Poll interval: 5000 ms\n";
        s += "Start command: systemctl --user start kiko-lite\n";
        s += "API token: "; s += token.isEmpty() ? "not set" : "env KIKO_API_TOKEN or ~/.kiko/api-token"; s += " (the token itself is never shown)\n";
        s += "\nSettings are read at start-up from the environment (KIKO_PORT, KIKO_API_TOKEN,\nKIKO_TRAY_COMMAND on Windows).  Editing here is not available yet.\n";
        m_settingsText->setText(s);
        m_aboutText->setText("kiko TDE tray applet\n\nGateway port: " + TQString::number(m_port) + "\nDB: " + TQString(getenv("HOME") ? getenv("HOME") : "~") + "/.kiko/kiko.db\n\nkiko is a local AI gateway/proxy.\nhttps://github.com/peterkokosharov/kiko\n");
    }

    int m_port;
    TQString m_shotDir;
    int m_shotIndex;
    TQTabWidget* m_tabs;
    TQWidget* m_statusPage; TQTextEdit* m_statusText;
    TQWidget* m_classesPage; TQTable* m_classesTable;
    TQWidget* m_keysPage; TQTable* m_keysTable;
    TQWidget* m_costsPage; TQLabel* m_costsSummary; TQTable* m_costsTable;
    TQWidget* m_settingsPage; TQTextEdit* m_settingsText;
    TQWidget* m_aboutPage; TQTextEdit* m_aboutText;
    KikoModelsPanel* m_models;
    KikoLogPanel* m_logs;
};

int main(int argc, char **argv) {
    TQApplication app(argc, argv);
    int port = 4000;
    const char* home = getenv("HOME");
    TQString db = home ? (TQString::fromUtf8(home) + "/.kiko/kiko.db") : "/tmp/kiko.db";
    TQString shotDir;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--screenshots") == 0 && i + 1 < argc) {
            shotDir = TQString::fromUtf8(argv[++i]);
        }
    }
    PanelsApp w(port, db, shotDir);
    w.show();
    app.setMainWidget(&w);
    return app.exec();
}


#include "test_panels_app.moc"
