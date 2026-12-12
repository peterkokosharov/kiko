// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
// AI models: claude-opus-4-6 (per the commit trailers of 2026-12-11)
/*
 * kiko-tqt3 Models Panel manual test app
 */

#include <tqapplication.h>
#include <tqmainwindow.h>
#include "../src/kiko_models_panel.h"

int main(int argc, char **argv) {
    TQApplication app(argc, argv);

    TQMainWindow mainWindow;
    mainWindow.setCaption("kiko-tqt3 Models Panel Test");
    mainWindow.resize(1000, 520);

    KikoModelsPanel *panel = new KikoModelsPanel(4000, TQString(""), &mainWindow);
    mainWindow.setCentralWidget(panel);

    mainWindow.show();
    panel->openEditor();
    app.setMainWidget(&mainWindow);

    return app.exec();
}
