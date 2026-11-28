/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: unknown (before 2026-11-24), claude-sonnet-5-5, claude-opus-5-5
 * Presenter tests with a fake view and a fake HTTP backend: no GUI, no sockets, any OS.
 */
#include "fake_view.h"
#include "kt_test.h"

static int g_enable_edit;   /* the test view offers the Edit models panel */
static int g_enable_exchange;   /* the test view offers the Export / Import window */
static fake_view V;
static kt_view   view;
static kt_presenter *P;

static int  g_svc_rc;
static char g_svc_msg[64];
static int  g_svc_calls;
static kt_action g_svc_last;

static int host_service(void *ctx, kt_action a, char *msg, size_t sz)
{
    (void)ctx;
    g_svc_calls++;
    g_svc_last = a;
    snprintf(msg, sz, "%s", g_svc_msg);
    return g_svc_rc;
}

static void settle(void)
{
    int i;
    for (i = 0; i < 4; i++) {
        kt_presenter_wait_idle(P, 3000);
        sleep_ms(10);
        fv_pump(&V);
    }
}

#define WAIT(cond) \
    do { int t_; for (t_ = 0; t_ < 400 && !(cond); t_++) { \
             kt_presenter_wait_idle(P, 50); fv_pump(&V); if (cond) break; sleep_ms(5); } } while (0)

static void setup(const char *health_body, int health_rc, const char *keystore_label)
{
    kt_config cfg;
    kt_host host;
    fake_reset();
    fake_set("/health", health_rc, 200, health_body);
    fv_init(&V, &view, keystore_label);
    if (g_enable_edit) fv_enable_edit(&view);
    if (g_enable_exchange) fv_enable_exchange(&view);
    memset(&cfg, 0, sizeof cfg);
    cfg.port = 4000;
    cfg.api_token = FAKE_TOKEN;
    cfg.token_source = "env KIKO_API_TOKEN";
    cfg.command_text = "kiko-lite serve";
    cfg.version = "9.9";
    cfg.poll_interval_ms = 3600000;   /* only the first poll runs; tests trigger more explicitly */
    cfg.start_grace_ms = 400;
    cfg.http = fake_http;
    host.ctx = NULL;
    host.service = host_service;
    g_svc_rc = 0;
    g_svc_calls = 0;
    snprintf(g_svc_msg, sizeof g_svc_msg, "kiko started");
    P = kt_presenter_new(&view, &host, &cfg);
    CHECK(P != NULL);
    CHECK_INT(kt_presenter_start(P), 0);
}

static void teardown(void)
{
    kt_presenter_stop(P);
    kt_presenter_wait_idle(P, 3000);
    fv_pump(&V);
    kt_presenter_free(P);
    P = NULL;
}

static int menu_index(const char *id)
{
    int i;
    for (i = 0; i < V.menu_n; i++)
        if (strcmp(V.menu_ids[i], id) == 0) return i;
    return -1;
}

static int menu_label_index(const char *label)
{
    int i;
    for (i = 0; i < V.menu_n; i++)
        if (strcmp(V.menu_labels[i], label) == 0) return i;
    return -1;
}

static const captured_dialog *last_dialog(const char *kind)
{
    int i;
    for (i = V.ndlg - 1; i >= 0; i--)
        if (strcmp(V.dlg[i].kind, kind) == 0) return &V.dlg[i];
    return NULL;
}

static int note_contains(const char *s)
{
    int i;
    for (i = 0; i < V.nnotes; i++)
        if (strstr(V.notes[i], s)) return 1;
    return 0;
}

static void open_and_wait(const char *id)
{
    int before = V.ndlg;
    V.events->on_menu_item(V.events->ctx, id);
    WAIT(V.ndlg > before);
}

static int token_leaked(void)
{
    int i;
    for (i = 0; i < V.ndlg; i++)
        if (strstr(V.dlg[i].summary, "SECRETTOKEN") || strstr(V.dlg[i].text, "SECRETTOKEN")
            || strstr(V.dlg[i].cells, "SECRETTOKEN"))
            return 1;
    for (i = 0; i < V.nnotes; i++)
        if (strstr(V.notes[i], "SECRETTOKEN")) return 1;
    return strstr(V.tooltip, "SECRETTOKEN") != NULL;
}

static void test_states_and_menu(void)
{
    int i;
    setup("{\"status\":\"ok\"}", 0, NULL);
    WAIT(V.state == KT_STATE_OK && kt_presenter_state(P) == KT_STATE_OK);
    CHECK_INT(V.state, KT_STATE_OK);
    CHECK(strstr(V.tooltip, "running") != NULL);
    CHECK(V.bound);

    i = menu_index(KT_ID_START);   CHECK(i >= 0); CHECK_INT(V.menu_enabled[i], 0);   /* running: no start */
    i = menu_index(KT_ID_STOP);    CHECK(i >= 0); CHECK_INT(V.menu_enabled[i], 1);
    i = menu_index(KT_ID_RESTART); CHECK(i >= 0); CHECK_INT(V.menu_enabled[i], 1);
    i = menu_label_index("Codex (coming)"); CHECK(i >= 0); CHECK_INT(V.menu_enabled[i], 0);
    CHECK(menu_index(KT_ID_STATUS) >= 0);
    CHECK(menu_index(KT_ID_LOGS) >= 0);
    CHECK(menu_index(KT_ID_MODELS) >= 0);
    CHECK(menu_index(KT_ID_CLASSES) >= 0);
    CHECK(menu_index(KT_ID_KEYS) >= 0);
    CHECK(menu_index(KT_ID_COSTS) >= 0);
    CHECK(menu_index(KT_ID_SETTINGS) >= 0);
    CHECK(menu_index(KT_ID_ABOUT) >= 0);
    CHECK(menu_index(KT_ID_QUIT) >= 0);
    CHECK(menu_label_index("kiko: running") == 0);

    /* kiko goes away: DOWN, start enabled, a notification */
    fake_set("/health", KT_HTTP_ERR_CONNECT, 0, "");
    kt_presenter_poll_now(P);
    WAIT(V.state == KT_STATE_DOWN);
    CHECK_INT(V.state, KT_STATE_DOWN);
    i = menu_index(KT_ID_START); CHECK_INT(V.menu_enabled[i], 1);
    i = menu_index(KT_ID_STOP);  CHECK_INT(V.menu_enabled[i], 0);
    CHECK(note_contains("stopped responding"));

    /* answers but not ok: DEGRADED (kiko-full says "healthy", kiko-lite says "ok") */
    fake_set("/health", 0, 200, "{\"status\":\"loading\"}");
    kt_presenter_poll_now(P);
    WAIT(V.state == KT_STATE_DEGRADED);
    CHECK_INT(V.state, KT_STATE_DEGRADED);
    fake_set("/health", 0, 200, "{\"status\":\"healthy\",\"classes\":{}}");
    kt_presenter_poll_now(P);
    WAIT(V.state == KT_STATE_OK);
    CHECK_INT(V.state, KT_STATE_OK);
    fake_set("/health", 0, 500, "not json at all");
    kt_presenter_poll_now(P);
    WAIT(V.state == KT_STATE_DEGRADED);
    CHECK_INT(V.state, KT_STATE_DEGRADED);

    settle();
    CHECK_INT(g_http_on_ui_thread, 0);   /* the UI thread never made an HTTP call */
    CHECK_INT(g_health_got_token, 0);    /* the token never goes to /health */
    teardown();
}

static void test_start_stop(void)
{
    int i;
    setup("{\"status\":\"ok\"}", KT_HTTP_ERR_CONNECT, NULL);
    WAIT(V.state == KT_STATE_DOWN);
    CHECK_INT(V.state, KT_STATE_DOWN);

    V.events->on_menu_item(V.events->ctx, KT_ID_START);
    CHECK_INT(V.state, KT_STATE_STARTING);                 /* immediate, before the worker ran */
    i = menu_index(KT_ID_START); CHECK_INT(V.menu_enabled[i], 0);   /* busy: all actions off */
    i = menu_index(KT_ID_RESTART); CHECK_INT(V.menu_enabled[i], 0);
    WAIT(note_contains("kiko started"));
    CHECK(note_contains("kiko started"));
    CHECK_INT(g_svc_calls, 1);
    CHECK_INT(g_svc_last, KT_ACT_START);
    settle();
    CHECK_INT(V.state, KT_STATE_STARTING);                 /* still refused, but inside the grace time */

    fake_set("/health", 0, 200, "{\"status\":\"ok\"}");
    kt_presenter_poll_now(P);
    WAIT(V.state == KT_STATE_OK);
    CHECK_INT(V.state, KT_STATE_OK);

    /* a failing stop reports the reason and does not hang the menu */
    g_svc_rc = -1;
    snprintf(g_svc_msg, sizeof g_svc_msg, "boom");
    V.events->on_menu_item(V.events->ctx, KT_ID_STOP);
    WAIT(note_contains("boom"));
    CHECK(note_contains("boom"));
    CHECK_INT(g_svc_last, KT_ACT_STOP);
    settle();
    i = menu_index(KT_ID_RESTART); CHECK_INT(V.menu_enabled[i], 1);

    /* after the grace time a dead kiko shows DOWN again */
    fake_set("/health", KT_HTTP_ERR_CONNECT, 0, "");
    g_svc_rc = 0;
    snprintf(g_svc_msg, sizeof g_svc_msg, "restarted");
    V.events->on_menu_item(V.events->ctx, KT_ID_RESTART);
    WAIT(note_contains("restarted"));
    CHECK_INT(g_svc_last, KT_ACT_RESTART);
    sleep_ms(500);                                          /* grace is 400 ms in this test */
    kt_presenter_poll_now(P);
    WAIT(V.state == KT_STATE_DOWN);
    CHECK_INT(V.state, KT_STATE_DOWN);
    teardown();
}

static void test_quit_and_default_action(void)
{
    setup("{\"status\":\"ok\"}", 0, NULL);
    WAIT(V.state == KT_STATE_OK);
    V.events->on_default_action(V.events->ctx);              /* double click opens Status */
    WAIT(last_dialog("status") != NULL);
    CHECK(last_dialog("status") != NULL);
    V.events->on_menu_item(V.events->ctx, "codex");          /* disabled item id: ignored */
    V.events->on_menu_item(V.events->ctx, "");
    V.events->on_menu_item(V.events->ctx, KT_ID_QUIT);
    CHECK_INT(V.quit_called, 1);
    CHECK_INT(g_svc_calls, 0);                               /* quitting does not stop kiko */
    teardown();
}

static void test_dialogs(void)
{
    const captured_dialog *d;

    setup("{\"status\":\"ok\"}", 0, "Open Credential Manager");
    WAIT(V.state == KT_STATE_OK);

    /* no management API yet: every API dialog says so, nothing crashes */
    open_and_wait(KT_ID_MODELS);
    d = last_dialog("models");
    CHECK(d != NULL);
    CHECK(strstr(d->summary, "not available") != NULL);
    CHECK_INT(d->nrows, 0);
    open_and_wait(KT_ID_STATUS);
    d = last_dialog("status");
    CHECK(strstr(d->text, "Health: HTTP 200") != NULL);
    CHECK(strstr(d->text, "Only the /health state is shown") != NULL);

    /* models and classes */
    fake_set("/kiko/v1/models", 0, 200,
             "{\"models\":[{\"name\":\"opus\",\"class\":\"OPUS\",\"roles_text\":\"OPUS, CODER, EYES\",\"enabled\":true,\"status\":\"ok\","
             "\"context_window\":1000000,\"max_output\":64000},"
             "{\"name\":\"haiku\",\"class\":\"HAIKU\",\"roles_text\":\"HAIKU\",\"enabled\":false,\"status\":\"unknown\","
             "\"context_window\":null}]}");
    open_and_wait(KT_ID_MODELS);
    d = last_dialog("models");
    CHECK_INT(d->nrows, 2);
    CHECK_INT(d->ncols, 6);
    CHECK(strstr(d->cells, "opus|OPUS, CODER, EYES|yes|ok|1M|64k\n") != NULL);
    CHECK(strstr(d->cells, "haiku|HAIKU|no|unknown|?|?\n") != NULL);
    fake_set("/kiko/v1/classes", 0, 200,
             "{\"classes\":[{\"name\":\"OPUS\",\"keyword\":\"opus\",\"role\":\"architect\"}]}");
    open_and_wait(KT_ID_CLASSES);
    CHECK(strstr(last_dialog("classes")->cells, "OPUS|opus|architect") != NULL);

    /* keys: names and present flags only; a value smuggled into the reply is never shown */
    fake_set("/kiko/v1/keys", 0, 200,
             "{\"keys\":[{\"name\":\"NVIDIA_API_KEY\",\"present\":true,\"value\":\"sk-LEAKEDVALUE123456\"},"
             "{\"name\":\"OPENAI_API_KEY\",\"present\":false},"
             "{\"name\":\"sk-AnotherLeak987654321\",\"present\":true}]}");
    open_and_wait(KT_ID_KEYS);
    d = last_dialog("keys");
    CHECK_INT(d->nrows, 3);
    CHECK(strstr(d->cells, "NVIDIA_API_KEY: *****|present\n") != NULL);
    CHECK(strstr(d->cells, "OPENAI_API_KEY: *****|missing\n") != NULL);
    CHECK(strstr(d->cells, "LEAKED") == NULL);
    CHECK(strstr(d->cells, "AnotherLeak") == NULL);
    CHECK(strstr(d->buttons, "open_keystore") != NULL);
    V.events->on_dialog_button(V.events->ctx, "keys", "open_keystore");
    CHECK_INT(V.keystore_opened, 1);

    /* costs and logs (logs are redacted a second time on our side) */
    fake_set("/kiko/v1/costs?days=30", 0, 200,
             "{\"days\":30,\"today_usd\":0.5,\"period_usd\":12.25,\"cap_usd\":50,"
             "\"per_model\":[{\"model\":\"sonnet\",\"usd\":12.25,\"tokens_in\":1000,\"tokens_out\":500}]}");
    open_and_wait(KT_ID_COSTS);
    d = last_dialog("costs");
    CHECK(strstr(d->summary, "12.2500") != NULL);
    CHECK(strstr(d->summary, "cap $50.00") != NULL);
    CHECK(strstr(d->cells, "sonnet|12.2500|1000|500") != NULL);
    fake_set("/kiko/v1/logs?lines=200", 0, 200,
             "{\"lines\":[\"2026-11-24 10:00:00,000 started\",\"2026-11-24 10:00:01,000 Authorization: Bearer abcdef.123456\"]}");
    open_and_wait(KT_ID_LOGS);
    d = last_dialog("logs");
    CHECK(strstr(d->text, "started\n") != NULL);
    CHECK(strstr(d->text, "[REDACTED]") < strstr(d->text, "started"));   /* newest entry first */
    CHECK(strstr(d->text, "abcdef") == NULL);
    CHECK(strstr(d->text, "[REDACTED]") != NULL);

    /* local dialogs show no token, only where it comes from */
    open_and_wait(KT_ID_SETTINGS);
    d = last_dialog("settings");
    CHECK(strstr(d->text, "env KIKO_API_TOKEN") != NULL);
    open_and_wait(KT_ID_ABOUT);
    CHECK(strstr(last_dialog("about")->text, "9.9") != NULL);

    /* error cases */
    fake_set("/kiko/v1/models", 0, 401, "{\"error\":{\"code\":\"unauthorized\",\"message\":\"bad token\"}}");
    open_and_wait(KT_ID_MODELS);
    CHECK(strstr(last_dialog("models")->summary, "refused the token") != NULL);
    fake_set("/kiko/v1/models", 0, 500, "{\"error\":{\"code\":\"internal\",\"message\":\"db locked\"}}");
    open_and_wait(KT_ID_MODELS);
    CHECK(strstr(last_dialog("models")->summary, "db locked") != NULL);
    fake_set("/kiko/v1/models", KT_HTTP_ERR_CONNECT, 0, "");
    open_and_wait(KT_ID_MODELS);
    CHECK(strstr(last_dialog("models")->summary, "not running") != NULL);
    fake_set("/kiko/v1/models", 0, 200, "<html>proxy page</html>");
    open_and_wait(KT_ID_MODELS);
    CHECK(strstr(last_dialog("models")->summary, "error") != NULL);

    /* the Refresh button rebuilds the same dialog */
    {
        int before = V.ndlg;
        V.events->on_dialog_button(V.events->ctx, "costs", "refresh");
        WAIT(V.ndlg > before);
        CHECK_STR(V.dlg[V.ndlg - 1].kind, "costs");
    }

    CHECK_INT(g_api_missing_token, 0);   /* every /kiko/ call carried the token */
    CHECK_INT(token_leaked(), 0);        /* and the token never reached the UI */
    CHECK_INT(g_http_on_ui_thread, 0);
    teardown();
}

static void test_set_class_hook(void)
{
    setup("{\"status\":\"ok\"}", 0, NULL);
    WAIT(V.state == KT_STATE_OK);
    CHECK_INT(kt_presenter_set_model_class(P, "a/b", "HAIKU"), -1);          /* path injection */
    CHECK_INT(kt_presenter_set_model_class(P, "opus", "haiku\"}"), -1);      /* JSON injection */
    CHECK_INT(kt_presenter_set_model_class(P, "", "HAIKU"), -1);
    CHECK_INT(kt_presenter_set_model_class(P, "..", "HAIKU"), -1);
    CHECK_INT(kt_presenter_set_model_class(P, "opus", "Haiku-1"), -1);   /* class is [A-Z0-9_]+ */
    fake_set("/kiko/v1/models/opus/class", 0, 200, "{\"name\":\"opus\",\"class\":\"HAIKU\"}");
    CHECK_INT(kt_presenter_set_model_class(P, "opus", "HAIKU"), 0);
    WAIT(note_contains("now class HAIKU"));
    CHECK(note_contains("Model opus is now class HAIKU"));
    CHECK_STR(g_last_post_path, "/kiko/v1/models/opus/class");
    CHECK_STR(g_last_post_body, "{\"class\":\"HAIKU\"}");
    fake_set("/kiko/v1/models/opus/class", 0, 404, "{\"error\":{\"message\":\"x\"}}");
    CHECK_INT(kt_presenter_set_model_class(P, "opus", "HAIKU"), 0);
    WAIT(note_contains("not available"));
    CHECK(note_contains("not available"));
    teardown();
}

/* ---------------------------------------------------------------- Edit models */

static const char *EM_MODELS =
    "{\"models\":[{\"name\":\"opus\",\"class\":\"OPUS\",\"roles\":[\"OPUS\",\"CODER\",\"EYES\"],\"enabled\":true,"
    "\"status\":\"ok\",\"context_window\":1000000,\"max_output\":64000},"
    "{\"name\":\"haiku\",\"class\":\"HAIKU\",\"roles\":[\"HAIKU\"],\"enabled\":false,\"status\":\"unknown\"}]}";
static const char *EM_MODELS_SERVER_MOVED =
    "{\"models\":[{\"name\":\"opus\",\"class\":\"OPUS\",\"roles\":[\"OPUS\",\"CODER\",\"EYES\"],\"enabled\":true,"
    "\"status\":\"down\"},"
    "{\"name\":\"haiku\",\"class\":\"HAIKU\",\"roles\":[\"HAIKU\"],\"enabled\":false,\"status\":\"ok\"},"
    "{\"name\":\"extra\",\"class\":\"EYES\",\"roles\":[\"EYES\"],\"enabled\":true}]}";
static const char *EM_MODELS_AFTER_SAVE =
    "{\"models\":[{\"name\":\"opus\",\"class\":\"CODER\",\"roles\":[\"CODER\",\"EYES\"],\"enabled\":true,"
    "\"status\":\"ok\"},"
    "{\"name\":\"haiku\",\"class\":\"HAIKU\",\"roles\":[\"HAIKU\"],\"enabled\":false,\"status\":\"unknown\"}]}";
static const char *EM_CLASSES =
    "{\"classes\":[{\"name\":\"OPUS\"},{\"name\":\"SONNET\"},{\"name\":\"HAIKU\"},{\"name\":\"CODER\"},{\"name\":\"EYES\"}]}";

static int cls_index(const char *name)
{
    static const char *const order[] = { "OPUS", "SONNET", "HAIKU", "CODER", "EYES" };
    int i;
    for (i = 0; i < 5; i++)
        if (strcmp(order[i], name) == 0) return i;
    return -1;
}

static void test_edit_models(void)
{
    int n0;
    g_enable_edit = 1;
    setup("{\"status\":\"ok\"}", 0, NULL);
    WAIT(V.state == KT_STATE_OK);
    fake_set("/kiko/v1/models", 0, 200, EM_MODELS);
    fake_set("/kiko/v1/classes", 0, 200, EM_CLASSES);

    /* the Models item opens the editor (focus), not the read-only table */
    V.events->on_menu_item(V.events->ctx, KT_ID_MODELS);
    WAIT(V.nedit > 0);
    CHECK(V.nedit > 0);
    CHECK_INT(V.ndlg, 0);
    CHECK_INT(V.edit_focus, 1);
    CHECK_INT(V.edit_rows, 2);
    CHECK_STR(V.edit_table, "opus|1|OPUS, CODER, EYES\nhaiku|0|HAIKU\n");

    /* edits change the state only; nothing is written; the re-show does not steal the focus */
    n0 = V.nedit;
    V.events->on_edit_role(V.events->ctx, 0, cls_index("OPUS"), 0);
    CHECK_INT(V.nedit, n0 + 1);
    CHECK_INT(V.edit_focus, 0);
    CHECK_STR(V.edit_table, "opus|1|CODER, EYES\nhaiku|0|HAIKU\n");
    CHECK_STR(V.edit_status, "1 unsaved change");
    V.events->on_edit_enabled(V.events->ctx, 1, 1);
    CHECK_INT(V.edit_dirty, 2);
    CHECK_STR(g_last_post_path, "");

    /* the last role is refused with a message */
    V.events->on_edit_role(V.events->ctx, 1, cls_index("HAIKU"), 0);
    CHECK(strstr(V.edit_status, "at least one role") != NULL);
    CHECK(strstr(V.edit_table, "haiku|1|HAIKU\n") != NULL);

    /* a poll while edits are pending: the server's new values arrive, the edits stay */
    fake_set("/kiko/v1/models", 0, 200, EM_MODELS_SERVER_MOVED);
    n0 = V.nedit;
    kt_presenter_poll_now(P);
    WAIT(V.nedit > n0);
    settle();
    CHECK_INT(V.edit_rows, 3);
    CHECK_STR(V.edit_table, "opus|1|CODER, EYES\nhaiku|1|HAIKU\nextra|1|EYES\n");
    CHECK_INT(V.edit_dirty, 2);
    CHECK_STR(g_last_post_path, "");

    /* Cancel drops the edits (back to the NEW server values), the window stays */
    V.events->on_edit_cancel(V.events->ctx);
    CHECK_STR(V.edit_table, "opus|1|OPUS, CODER, EYES\nhaiku|0|HAIKU\nextra|1|EYES\n");
    CHECK_STR(V.edit_status, "Changes discarded");

    /* Save with nothing to save */
    V.events->on_edit_save(V.events->ctx);
    CHECK_STR(V.edit_status, "No changes");

    /* Save: roles of opus (untick OPUS) + enable haiku; haiku's ping fails -> put back, opus kept */
    V.events->on_edit_role(V.events->ctx, 0, cls_index("OPUS"), 0);
    V.events->on_edit_enabled(V.events->ctx, 1, 1);
    fake_set("/kiko/v1/models/opus/roles", 0, 200, "{\"name\":\"opus\"}");
    fake_set("/kiko/v1/models/haiku/enabled", 0, 409,
             "{\"error\":{\"code\":\"ping_failed\",\"message\":\"haiku did not answer, left disabled\"}}");
    fake_set("/kiko/v1/models", 0, 200, EM_MODELS_AFTER_SAVE);
    V.events->on_edit_save(V.events->ctx);
    CHECK_INT(V.edit_busy, 1);
    CHECK_STR(V.edit_status, "Saving...");
    V.events->on_edit_enabled(V.events->ctx, 0, 0);          /* ignored while saving */
    CHECK_INT(V.edit_busy, 1);
    WAIT(strstr(V.edit_status, "changed") != NULL);
    CHECK(strstr(V.edit_status, "1 model changed. Failed: haiku enabled:") != NULL);
    CHECK(strstr(V.edit_status, "left disabled") != NULL);
    CHECK_INT(V.edit_busy, 0);
    settle();                                                 /* the reload after the save */
    CHECK_STR(V.edit_table, "opus|1|CODER, EYES\nhaiku|0|HAIKU\n");
    CHECK_INT(V.edit_dirty, 0);
    CHECK_STR(g_last_post_path, "/kiko/v1/models/haiku/enabled");   /* roles first, enabled last */
    CHECK_STR(g_last_post_body, "{\"enabled\":true}");

    /* a successful enable */
    V.events->on_edit_enabled(V.events->ctx, 1, 1);
    fake_set("/kiko/v1/models/haiku/enabled", 0, 200, "{\"name\":\"haiku\",\"enabled\":true}");
    V.events->on_edit_save(V.events->ctx);
    WAIT(strstr(V.edit_status, "2 models changed") != NULL || strstr(V.edit_status, "1 model changed") != NULL);
    CHECK_STR(V.edit_status, "1 model changed");

    /* closing drops edits and stops the poll refresh */
    V.events->on_edit_enabled(V.events->ctx, 0, 0);
    V.events->on_edit_closed(V.events->ctx);
    n0 = V.nedit;
    kt_presenter_poll_now(P);
    settle();
    CHECK_INT(V.nedit, n0);

    /* reopened: fresh state, nothing dirty */
    V.events->on_menu_item(V.events->ctx, KT_ID_MODELS);
    WAIT(V.nedit > n0);
    CHECK_INT(V.edit_dirty, 0);
    CHECK_STR(V.edit_status, "");

    /* the API is not there: the window shows the reason */
    fake_set("/kiko/v1/models", 0, 401, "{\"error\":{\"message\":\"bad token\"}}");
    n0 = V.nedit;
    V.events->on_dialog_button(V.events->ctx, "models", "refresh");
    WAIT(V.nedit > n0);
    CHECK(strstr(V.edit_status, "refused the token") != NULL);

    CHECK_INT(g_api_missing_token, 0);
    CHECK_INT(g_http_on_ui_thread, 0);
    teardown();
    g_enable_edit = 0;
}

static const char *PK_MODELS =
    "{\"models\":["
    "{\"name\":\"opus\",\"class\":\"OPUS\",\"roles\":[\"OPUS\"],\"enabled\":true,\"status\":\"ok\","
    "\"key_ref\":\"keystore:ANTHROPIC_API_KEY\",\"key_present\":true,\"key_hint\":\"wxyz\","
    "\"last_ping_at\":null,\"last_ping_ok\":null,\"last_ping_ms\":null,\"last_ping_error\":null},"
    "{\"name\":\"gem\",\"class\":\"SONNET\",\"roles\":[\"SONNET\"],\"enabled\":false,\"status\":\"unknown\","
    "\"key_ref\":null,\"key_present\":false,\"key_hint\":null,"
    "\"last_ping_at\":null,\"last_ping_ok\":null,\"last_ping_ms\":null,\"last_ping_error\":null}]}";

static void test_ping_key_ref_exchange(void)
{
    int n0, i, has_item = 0;
    g_enable_edit = 1;
    g_enable_exchange = 1;
    setup("{\"status\":\"ok\"}", 0, NULL);
    WAIT(V.state == KT_STATE_OK);
    fake_set("/kiko/v1/models", 0, 200, PK_MODELS);
    fake_set("/kiko/v1/classes", 0, 200, EM_CLASSES);
    V.events->on_menu_item(V.events->ctx, KT_ID_MODELS);
    WAIT(V.nedit > 0);
    CHECK_STR(V.edit_extra, "opus|keystore:ANTHROPIC_API_KEY|1|never|not checked yet - press Ping\n"
                            "gem|no key set|0|never|not checked yet - press Ping\n");

    /* Ping one row: "pinging..." at once (UI thread), the call on a worker, the answer updates the row */
    fake_set("/kiko/v1/models/opus/ping", 0, 200,
             "{\"name\":\"opus\",\"ok\":true,\"ms\":340,\"error\":null,\"at\":\"2026-11-28T08:00:00+00:00\"}");
    V.events->on_edit_ping(V.events->ctx, 0);
    CHECK(strstr(V.edit_extra, "opus|keystore:ANTHROPIC_API_KEY|1|pinging...|pinging...") != NULL);
    CHECK_STR(V.edit_status, "opus: pinging... (up to 40 s)");
    WAIT(strstr(V.edit_status, "ping ok") != NULL);
    CHECK_STR(V.edit_status, "opus: ping ok, 340 ms");
    CHECK(strstr(V.edit_extra, " ok, 340 ms\ngem|") != NULL);
    CHECK_STR(g_last_post_path, "/kiko/v1/models/opus/ping");
    settle();                                                    /* the reload after the ping */

    /* Ping all: a refusal (cap) and a failure come back as status lines */
    fake_set("/kiko/v1/models/opus/ping", 0, 200,
             "{\"name\":\"opus\",\"ok\":false,\"ms\":40000,\"error\":\"timeout\",\"at\":\"2026-11-28T08:00:00Z\"}");
    fake_set("/kiko/v1/models/gem/ping", 0, 409,
             "{\"error\":{\"code\":\"cap_reached\",\"message\":\"gem is a paid model and the monthly cap is reached\"}}");
    V.events->on_edit_ping(V.events->ctx, -1);
    CHECK(strstr(V.edit_status, "pinging 2 models") != NULL);
    WAIT(strstr(V.edit_status, "cap is reached") != NULL);
    CHECK_STR(V.edit_status, "gem: not pinged - the monthly cap is reached (nothing was sent)");
    CHECK(strstr(V.edit_extra, "failed: timeout\n") != NULL);
    CHECK(strstr(V.edit_extra, "pinging...") == NULL);
    settle();

    /* key reference: a bad one never leaves the tray; a good one is posted, then reloaded */
    V.events->on_edit_key_ref(V.events->ctx, 1, "sk-ant-api03-SECRET");
    CHECK(strstr(V.edit_status, "gem: that is not a valid NAME") != NULL);
    CHECK(strstr(g_last_post_body, "SECRET") == NULL);
    fake_set("/kiko/v1/models/gem/key_ref", 0, 200, "{\"name\":\"gem\",\"key_ref\":\"env:GEMINI_API_KEY\",\"key_present\":false}");
    V.events->on_edit_key_ref(V.events->ctx, 1, " env:GEMINI_API_KEY ");
    WAIT(strstr(V.edit_status, "key reference set") != NULL);
    CHECK_STR(V.edit_status, "gem: key reference set (no key found under that name yet)");
    CHECK_STR(g_last_post_path, "/kiko/v1/models/gem/key_ref");
    CHECK_STR(g_last_post_body, "{\"key_ref\":\"env:GEMINI_API_KEY\"}");
    fake_set("/kiko/v1/models/gem/key_ref", 0, 400, "{\"error\":{\"code\":\"bad_request\",\"message\":\"key_ref looks like a key VALUE\"}}");
    V.events->on_edit_key_ref(V.events->ctx, 1, "keystore:OTHER");
    WAIT(strstr(V.edit_status, "not set") != NULL);
    CHECK_STR(V.edit_status, "gem: key reference not set - key_ref looks like a key VALUE");
    settle();

    /* Export / Import: the menu item, export, preview, apply, doctor */
    for (i = 0; i < V.menu_n; i++)
        if (strcmp(V.menu_ids[i], KT_ID_EXCHANGE) == 0) has_item = 1;
    CHECK(has_item);
    V.events->on_menu_item(V.events->ctx, KT_ID_EXCHANGE);
    CHECK_INT(V.nshow_exchange, 1);
    {
        kt_exchange_req rq;
        memset(&rq, 0, sizeof rq);
        rq.action = KT_EX_EXPORT;
        rq.fmt = "yaml";
        fake_set("/kiko/v1/export?format=yaml", 0, 200, "kiko_models:\n  version: 1\n");
        n0 = V.nex;
        V.events->on_exchange(V.events->ctx, &rq);
        WAIT(V.nex > n0);
        CHECK_INT(V.ex_action, KT_EX_EXPORT);
        CHECK_INT(V.ex_ok, 1);
        CHECK_STR(V.ex_data, "kiko_models:\n  version: 1\n");

        rq.action = KT_EX_PREVIEW;
        rq.data = "kiko_models: {}\n";
        rq.len = strlen(rq.data);
        rq.retarget = 1;
        fake_set("/kiko/v1/import?format=yaml&dry_run=1&allow_retarget=1", 0, 200,
                 "{\"dry_run\":true,\"applied\":false,\"added\":[{\"name\":\"n\",\"model\":\"m\",\"roles\":[\"HAIKU\"]}],"
                 "\"changed\":[],\"unchanged\":[],\"removed\":[],\"losses\":[],\"errors\":[]}");
        n0 = V.nex;
        V.events->on_exchange(V.events->ctx, &rq);
        WAIT(V.nex > n0);
        CHECK_INT(V.ex_can_apply, 1);
        CHECK_STR(V.ex_message, "check the list, then Apply");
        CHECK(strstr(V.ex_text, "+ n  ->  m  [HAIKU]  (added disabled)") != NULL);
        CHECK_STR(g_last_post_body, "kiko_models: {}\n");

        rq.action = KT_EX_APPLY;
        fake_set("/kiko/v1/import?format=yaml&dry_run=0&allow_retarget=1", 0, 400,
                 "{\"applied\":false,\"added\":[],\"changed\":[],\"unchanged\":[],\"removed\":[],"
                 "\"errors\":[\"the database refused the import\"]}");
        n0 = V.nex;
        V.events->on_exchange(V.events->ctx, &rq);
        WAIT(V.nex > n0);
        CHECK_INT(V.ex_ok, 0);
        CHECK_STR(V.ex_message, "import failed - nothing was written");
        CHECK(strstr(V.ex_text, "ERROR: the database refused the import") != NULL);

        rq.data = "a\0b";                                         /* a binary file never leaves the tray */
        rq.len = 3;
        n0 = V.nex;
        V.events->on_exchange(V.events->ctx, &rq);
        WAIT(V.nex > n0);
        CHECK_STR(V.ex_message, "this is not a text file");

        memset(&rq, 0, sizeof rq);
        rq.action = KT_EX_DOCTOR;
        fake_set("/kiko/v1/doctor", 0, 200, "{\"summary\":{\"models\":2,\"enabled\":1},\"problems\":[]}");
        n0 = V.nex;
        V.events->on_exchange(V.events->ctx, &rq);
        WAIT(V.nex > n0);
        CHECK_INT(V.ex_ok, 1);
        CHECK(strstr(V.ex_text, "2 models, 1 enabled") == V.ex_text);
    }
    CHECK_INT(g_api_missing_token, 0);
    CHECK_INT(g_http_on_ui_thread, 0);
    teardown();
    g_enable_edit = 0;
    g_enable_exchange = 0;
}

int main(void)
{
    kt_mutex_init(&g_http_mu);
    test_states_and_menu();
    test_start_stop();
    test_quit_and_default_action();
    test_dialogs();
    test_set_class_hook();
    test_edit_models();
    test_ping_key_ref_exchange();
    KT_TEST_DONE();
}
