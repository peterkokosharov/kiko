// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
// AI models: claude-opus-4-6 (per the commit trailers of 2026-12-11)
/*
 * kiko-tqt3 info dialogs manual test app (Status/Keys/Costs/Settings/Classes/About)
 */

#include <tqapplication.h>
#include <tqmainwindow.h>
#include <tqpushbutton.h>
#include <tqvbox.h>
#include <tqwidget.h>
#include <tqdialog.h>
#include <tqtextedit.h>
#include <tqtable.h>
#include <tqheader.h>
#include <tqlabel.h>
#include <tqlineedit.h>
#include <tqfile.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>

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
    kt_http_resp resp;
    memset(&resp, 0, sizeof(resp));
    TQString token = readToken();
    char bearerBuf[512];
    const char* bearer = 0;
    if (!token.isEmpty()) { strncpy(bearerBuf, (const char*)token.utf8(), sizeof(bearerBuf)-1); bearerBuf[sizeof(bearerBuf)-1]=0; bearer=bearerBuf; }
    int rc = kt_http_request("GET", port, path, bearer, 0, 5000, &resp);
    TQString out;
    if (rc != KT_HTTP_OK) { if (outStatus) *outStatus = 0; out = TQString("Request failed (rc=") + TQString::number(rc) + ")"; }
    else { if (outStatus) *outStatus = resp.status; out = TQString::fromUtf8(resp.body ? resp.body : ""); }
    kt_http_resp_free(&resp);
    return out;
}

static void showText(TQWidget* parent, const char* title, const TQString& text) {
    TQDialog* dlg = new TQDialog(parent, "dlg", false);
    dlg->setCaption(title);
    TQVBoxLayout* lay = new TQVBoxLayout(dlg, 8);
    TQTextEdit* te = new TQTextEdit(dlg); te->setReadOnly(true); te->setText(text); lay->addWidget(te);
    TQPushButton* btn = new TQPushButton("Close", dlg); dlg->connect(btn, TQ_SIGNAL(clicked()), dlg, TQ_SLOT(accept())); lay->addWidget(btn);
    dlg->resize(700, 500); dlg->show();
}

class TestWin : public TQWidget {
    TQ_OBJECT
public:
    TestWin() : TQWidget(0, "test_info_dialogs") {
        setCaption("kiko-tqt3 Info Dialogs Test");
        TQVBoxLayout* box = new TQVBoxLayout(this, 8);
        TQPushButton* bStatus = new TQPushButton("Status", this);
        TQPushButton* bClasses = new TQPushButton("Model classes", this);
        TQPushButton* bKeys = new TQPushButton("Keys", this);
        TQPushButton* bCosts = new TQPushButton("Costs", this);
        TQPushButton* bSettings = new TQPushButton("Settings", this);
        TQPushButton* bAbout = new TQPushButton("About", this);
        box->addWidget(bStatus); box->addWidget(bClasses); box->addWidget(bKeys);
        box->addWidget(bCosts); box->addWidget(bSettings); box->addWidget(bAbout);
        connect(bStatus, TQ_SIGNAL(clicked()), this, TQ_SLOT(onStatus()));
        connect(bClasses, TQ_SIGNAL(clicked()), this, TQ_SLOT(onClasses()));
        connect(bKeys, TQ_SIGNAL(clicked()), this, TQ_SLOT(onKeys()));
        connect(bCosts, TQ_SIGNAL(clicked()), this, TQ_SLOT(onCosts()));
        connect(bSettings, TQ_SIGNAL(clicked()), this, TQ_SLOT(onSettings()));
        connect(bAbout, TQ_SIGNAL(clicked()), this, TQ_SLOT(onAbout()));
        resize(260, 260);
    }
private slots:
    void onStatus() { int st=0; TQString body = fetchBody(4000, "/kiko/v1/status", &st); showText(this, "Status", TQString("HTTP ")+TQString::number(st)+"\n\n"+body); }
    void onClasses() { int st=0; TQString body=fetchBody(4000, "/kiko/v1/classes", &st); cJSON* root=cJSON_Parse(body.utf8()); cJSON* arr=root?(cJSON_IsArray(root)?root:cJSON_GetObjectItem(root,"classes")):0; if(arr&&cJSON_IsArray(arr)){int n=cJSON_GetArraySize(arr); TQDialog* dlg=new TQDialog(this,"c",false); dlg->setCaption("Classes"); TQVBoxLayout* lay=new TQVBoxLayout(dlg,8); TQTable* t=new TQTable(n,3,dlg); t->horizontalHeader()->setLabel(0,"Name"); t->horizontalHeader()->setLabel(1,"Keyword"); t->horizontalHeader()->setLabel(2,"Role"); for(int i=0;i<n;i++){cJSON* it=cJSON_GetArrayItem(arr,i); cJSON* a=cJSON_GetObjectItem(it,"name"); cJSON* b=cJSON_GetObjectItem(it,"keyword"); cJSON* c=cJSON_GetObjectItem(it,"role"); t->setText(i,0,a&&cJSON_IsString(a)?a->valuestring:""); t->setText(i,1,b&&cJSON_IsString(b)?b->valuestring:""); t->setText(i,2,c&&cJSON_IsString(c)?c->valuestring:""); } lay->addWidget(t); TQPushButton* btn=new TQPushButton("Close",dlg); dlg->connect(btn,TQ_SIGNAL(clicked()),dlg,TQ_SLOT(accept())); lay->addWidget(btn); dlg->resize(820,520); dlg->show(); cJSON_Delete(root); return;} if(root)cJSON_Delete(root); showText(this,"Classes",body); }
    void onKeys() { int st=0; TQString body=fetchBody(4000, "/kiko/v1/keys", &st); cJSON* root=cJSON_Parse(body.utf8()); cJSON* arr=root?(cJSON_IsArray(root)?root:cJSON_GetObjectItem(root,"keys")):0; if(arr&&cJSON_IsArray(arr)){int n=cJSON_GetArraySize(arr); TQDialog* dlg=new TQDialog(this,"k",false); dlg->setCaption("Keys"); TQVBoxLayout* lay=new TQVBoxLayout(dlg,8); TQTable* t=new TQTable(n,2,dlg); t->horizontalHeader()->setLabel(0,"Key"); t->horizontalHeader()->setLabel(1,"Status"); for(int i=0;i<n;i++){cJSON* it=cJSON_GetArrayItem(arr,i); cJSON* name=cJSON_GetObjectItem(it,"name"); cJSON* present=cJSON_GetObjectItem(it,"present"); char label[96]; kt_mask_key_label(label,sizeof label,(name&&cJSON_IsString(name))?name->valuestring:""); t->setText(i,0,label); t->setText(i,1,kt_mask_status_word(present&&cJSON_IsTrue(present)?1:0)); } lay->addWidget(t); TQPushButton* btn=new TQPushButton("Close",dlg); dlg->connect(btn,TQ_SIGNAL(clicked()),dlg,TQ_SLOT(accept())); lay->addWidget(btn); dlg->resize(460,520); dlg->show(); cJSON_Delete(root); return;} if(root)cJSON_Delete(root); showText(this,"Keys",body); }
    void onCosts() { int st=0; TQString body=fetchBody(4000, "/kiko/v1/costs?days=30", &st); showText(this, "Costs", TQString("HTTP ")+TQString::number(st)+"\n\n"+body); }
    void onSettings() { showText(this, "Settings", "kiko address: http://127.0.0.1:4000\nPoll interval: 5000 ms\nStart command: systemctl --user start kiko-lite\nAPI token: (test app)\n"); }
    void onAbout() { showText(this, "About", "kiko-tray test app\n"); }
};

int main(int argc, char **argv) {
    TQApplication app(argc, argv);
    TestWin w;
    w.show();
    app.setMainWidget(&w);
    return app.exec();
}

#include "test_info_dialogs_app.moc"
