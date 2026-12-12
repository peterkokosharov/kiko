// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
// AI models: claude-opus-4-6 (per the commit trailers of 2026-12-11)
/*
 * kiko-tqt3 Models Panel smoke tests
 */

#include "test_runner.h"

#include <tqapplication.h>
#include <tqwidget.h>
#include "../src/kiko_models_panel.h"

static bool test_models_panel_constructs() {
    KikoModelsPanel panel(4000, TQString(""));
    ASSERT_TRUE(panel.isVisible() == false, "panel should start hidden");
    return true;
}

static bool test_models_panel_has_expected_caption() {
    KikoModelsPanel panel(4000, TQString(""));
    ASSERT_STR_EQ(panel.caption().utf8().data(), "kiko - Edit models");
    return true;
}

TEST_SUITE(kiko_models_panel);

void kiko_models_panel_register_all() {
    test_suite_init(&kiko_models_panel, "kiko_models_panel");
    test_suite_add(&kiko_models_panel, "constructs_hidden", test_models_panel_constructs);
    test_suite_add(&kiko_models_panel, "has_expected_caption", test_models_panel_has_expected_caption);
}

int main(int argc, char **argv) {
    kiko_models_panel_register_all();
    return run_all_tests(argc, argv);
}
