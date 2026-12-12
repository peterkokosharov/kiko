/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 * Tests of the Providers screen: the list and its cells, the form checks and bodies (kt_backend_form.c), and the
 * presenter's calls (kt_backend_ops.c through the presenter, with the fake view and fake HTTP backend).
 */
#include "fake_view.h"
#include "kt_backend_form.h"
#include "kt_backend_ops.h"
#include "kt_json.h"
#include "kt_test.h"

static fake_view V;
static kt_view   view;
static kt_presenter *P;

static const char *LIST =
    "{\"backends\":["
    "{\"name\":\"nvidia\",\"kind\":\"provider\",\"provider_type\":\"nvidia\",\"base_url\":\"https://integrate.api.nvidia.com/v1\","
    "\"profile\":\"FREE\",\"key_ref\":\"/free/NVIDIA_API_KEY\",\"key_present\":true,\"enabled\":true,\"managed\":false,"
    "\"confidential_ok\":true,\"status\":\"ok\",\"status_ms\":120,\"models\":3,\"port\":null,\"note\":null},"
    "{\"name\":\"opencode\",\"kind\":\"openai_compat\",\"base_url\":\"https://opencode.ai/inference/openai/v1\","
    "\"profile\":\"FREE\",\"key_ref\":\"/free/OPENCODE_API_KEY\",\"key_present\":false,\"enabled\":true,"
    "\"confidential_ok\":false,\"status\":\"down\",\"status_error\":\"HTTP 401\",\"models\":0},"
    "{\"name\":\"claude-comp\",\"kind\":\"cli_gateway\",\"base_url\":\"http://127.0.0.1:4100/v1\",\"managed\":true,"
    "\"launcher\":\"cgw\",\"port\":4100,\"autostart\":true,\"profile\":\"WORK\",\"key_ref\":\"env:CGW_TOKEN\","
    "\"allow_env_keys\":true,\"key_present\":true,\"key_legacy\":false,\"enabled\":false,\"models\":2,"
    "\"note\":\"log in first\"}]}";

static kt_bklist *parsed(void)
{
    kt_json *j = kt_json_parse(LIST, strlen(LIST));
    kt_bklist *l = kt_bk_list_parse(kt_json_get(j, "backends"));
    kt_json_free(j);
    return l;
}

static void cells(const kt_bklist *l, int row, char out[KT_BK_NCOLS][80])
{
    int c;
    for (c = 0; c < KT_BK_NCOLS; c++) kt_bk_cell(kt_bk_list_get(l, row), c, out[c], 80);
}

static void test_list_and_cells(void)
{
    kt_bklist *l = parsed();
    char c[KT_BK_NCOLS][80], line[300];
    CHECK_INT(kt_bk_list_count(l), 3);
    CHECK_INT(kt_bk_list_find(l, "opencode"), 1);
    CHECK_INT(kt_bk_list_find(l, "nope"), -1);
    cells(l, 0, c);
    CHECK_STR(c[0], "nvidia"); CHECK_STR(c[1], "provider"); CHECK_STR(c[2], "FREE");
    CHECK_STR(c[3], "integrate.api.nvidia.com/v1"); CHECK_STR(c[4], "present"); CHECK_STR(c[5], "ok 120 ms");
    CHECK_STR(c[6], "3");
    cells(l, 1, c);
    CHECK_STR(c[2], "FREE !c");                  /* may log or train on data */
    CHECK_STR(c[4], "missing");
    CHECK_STR(c[5], "down: HTTP 401");
    cells(l, 2, c);
    CHECK_STR(c[3], "127.0.0.1:4100");           /* a local gateway shows its port */
    CHECK_STR(c[5], "disabled");
    CHECK_STR(kt_bk_column_name(4), "Key");
    kt_bk_describe(kt_bk_list_get(l, 2), line, sizeof line);
    CHECK(strstr(line, "managed") != NULL);
    CHECK(strstr(line, "log in first") != NULL);
    CHECK(kt_bk_matches(kt_bk_list_get(l, 1), " OPENCODE "));
    CHECK(kt_bk_matches(kt_bk_list_get(l, 0), "nvidia.com"));
    CHECK(!kt_bk_matches(kt_bk_list_get(l, 0), "groq"));
    CHECK_INT(kt_bk_list_count(NULL), 0);
    kt_bk_list_free(l);
    CHECK_INT(kt_bk_catalogue_count(), 8);
    CHECK_STR(kt_bk_catalogue_name(5), "opencode");
}

static void valid_new(kt_bk_form *f)
{
    kt_bk_form_new(f);
    snprintf(f->name, sizeof f->name, "myprov");
    snprintf(f->base_url, sizeof f->base_url, "https://api.example.org/v1");
}

static int bad(const kt_bk_form *f, const kt_bklist *l, const char *text)
{
    char err[300];
    int r = kt_bk_validate(f, l, err, sizeof err);
    if (text && (r == KT_BK_OK || !strstr(err, text))) { printf("message was: %s\n", err); kt_failures++; }
    return r;
}

static void test_validate(void)
{
    kt_bklist *l = parsed();
    kt_bk_form f;
    valid_new(&f);
    CHECK_INT(bad(&f, l, NULL), KT_BK_OK);
    f.name[0] = '\0';                                  CHECK_INT(bad(&f, l, "type a name"), KT_BK_F_NAME);
    snprintf(f.name, sizeof f.name, "My_Prov");        CHECK_INT(bad(&f, l, "lower case"), KT_BK_F_NAME);
    snprintf(f.name, sizeof f.name, "9prov");          CHECK_INT(bad(&f, l, "lower case"), KT_BK_F_NAME);
    snprintf(f.name, sizeof f.name, "nvidia");         CHECK_INT(bad(&f, l, "already exists"), KT_BK_F_NAME);
    valid_new(&f);
    snprintf(f.kind, sizeof f.kind, "weird");          CHECK_INT(bad(&f, l, "kind must be"), KT_BK_F_KIND);
    valid_new(&f);
    snprintf(f.profile, sizeof f.profile, "ZED");      CHECK_INT(bad(&f, l, "profile must be"), KT_BK_F_PROFILE);
    valid_new(&f);
    f.base_url[0] = '\0';                              CHECK_INT(bad(&f, l, "base URL is required"), KT_BK_F_URL);
    snprintf(f.base_url, sizeof f.base_url, "ftp://x"); CHECK_INT(bad(&f, l, "http:// or https://"), KT_BK_F_URL);
    snprintf(f.base_url, sizeof f.base_url, "http://api.example.org/v1");
    CHECK_INT(bad(&f, l, "needs an https URL"), KT_BK_F_URL);
    snprintf(f.base_url, sizeof f.base_url, "https://127.0.0.1:9/v1");
    CHECK_INT(bad(&f, l, "needs an https URL"), KT_BK_F_URL);
    snprintf(f.kind, sizeof f.kind, "local_proxy");
    CHECK_INT(bad(&f, l, NULL), KT_BK_OK);                      /* loopback is fine for a local proxy */
    snprintf(f.base_url, sizeof f.base_url, "http://example.org:4100/v1");
    CHECK_INT(bad(&f, l, "must be on loopback"), KT_BK_F_URL);
    snprintf(f.kind, sizeof f.kind, "provider");
    f.base_url[0] = '\0';                                       /* a provider's base is fixed by kiko */
    CHECK_INT(bad(&f, l, NULL), KT_BK_OK);
    /* managed */
    valid_new(&f);
    snprintf(f.kind, sizeof f.kind, "cli_gateway");
    snprintf(f.base_url, sizeof f.base_url, "http://127.0.0.1:4101/v1");
    f.managed = 1;
    CHECK_INT(bad(&f, l, "launcher"), KT_BK_F_LAUNCHER);
    snprintf(f.launcher, sizeof f.launcher, "cgw");
    CHECK_INT(bad(&f, l, NULL), KT_BK_OK);
    snprintf(f.port, sizeof f.port, "80");              CHECK_INT(bad(&f, l, "1024 to 65535"), KT_BK_F_PORT);
    snprintf(f.port, sizeof f.port, "x1");              CHECK_INT(bad(&f, l, "must be a number"), KT_BK_F_PORT);
    snprintf(f.port, sizeof f.port, "4101");            CHECK_INT(bad(&f, l, NULL), KT_BK_OK);
    snprintf(f.kind, sizeof f.kind, "local_proxy");     CHECK_INT(bad(&f, l, "Only a cli_gateway"), KT_BK_F_KIND);
    /* profile and confidentiality */
    valid_new(&f);
    snprintf(f.profile, sizeof f.profile, "WORK");
    f.confidential_ok = 0;                              CHECK_INT(bad(&f, l, "cannot have profile WORK"), KT_BK_F_CONF);
    /* keys: names only */
    valid_new(&f);
    snprintf(f.key, sizeof f.key, "sk-abcdefgh1234567890");
    CHECK_INT(bad(&f, l, "Never paste the key itself"), KT_BK_F_KEY);
    snprintf(f.key, sizeof f.key, "MY_KEY");            CHECK_INT(bad(&f, l, NULL), KT_BK_OK);
    snprintf(f.key, sizeof f.key, "/free/MY_KEY");      CHECK_INT(bad(&f, l, "names profile free"), KT_BK_F_KEY);
    snprintf(f.profile, sizeof f.profile, "FREE");      CHECK_INT(bad(&f, l, NULL), KT_BK_OK);
    snprintf(f.key, sizeof f.key, "env:MY_KEY");        CHECK_INT(bad(&f, l, "Allow env keys"), KT_BK_F_KEY);
    f.allow_env_keys = 1;                               CHECK_INT(bad(&f, l, NULL), KT_BK_OK);
    snprintf(f.key, sizeof f.key, "vault:MY_KEY");      CHECK_INT(bad(&f, l, "env, keystore or dotenv"), KT_BK_F_KEY);
    snprintf(f.key, sizeof f.key, "/secret/MY_KEY");    CHECK_INT(bad(&f, l, "work, personal or free"), KT_BK_F_KEY);
    snprintf(f.key, sizeof f.key, "1BAD");              CHECK_INT(bad(&f, l, "letters, digits"), KT_BK_F_KEY);
    valid_new(&f);
    snprintf(f.note, sizeof f.note, "two\nlines");      CHECK_INT(bad(&f, l, "one line"), KT_BK_F_NOTE);
    /* from the catalogue: only the name is checked */
    kt_bk_form_new(&f);
    snprintf(f.name, sizeof f.name, "groq");
    f.base_url[0] = '\0';
    f.from_catalogue = 1;
    CHECK_INT(bad(&f, l, NULL), KT_BK_OK);
    snprintf(f.name, sizeof f.name, "opencode");        CHECK_INT(bad(&f, l, "already exists"), KT_BK_F_NAME);
    kt_bk_list_free(l);
}

static void test_bodies(void)
{
    kt_bklist *l = parsed();
    kt_bk_form f, before, now;
    char *b;
    char ref[112];
    valid_new(&f);
    snprintf(f.profile, sizeof f.profile, "FREE");
    snprintf(f.key, sizeof f.key, "MY_KEY");
    kt_bk_key_ref(&f, ref, sizeof ref);
    CHECK_STR(ref, "/free/MY_KEY");
    b = kt_bk_create_body(&f);
    CHECK(b && strstr(b, "\"name\":\"myprov\"") && strstr(b, "\"kind\":\"openai_compat\"")
          && strstr(b, "\"key_ref\":\"/free/MY_KEY\"") && strstr(b, "\"profile\":\"FREE\"")
          && strstr(b, "\"confidential_ok\":true") && !strstr(b, "\"port\""));
    free(b);
    kt_bk_form_new(&f);
    snprintf(f.name, sizeof f.name, "groq");
    f.from_catalogue = 1;
    b = kt_bk_create_body(&f);
    CHECK_STR(b, "{\"name\":\"groq\",\"from_catalogue\":true}");
    free(b);
    /* edit: only the changed fields */
    kt_bk_form_from(kt_bk_list_get(l, 1), &before);
    CHECK_STR(before.orig, "opencode");
    CHECK_STR(before.key, "/free/OPENCODE_API_KEY");
    now = before;
    b = kt_bk_update_body(&now, &before);
    CHECK_STR(b, "{}");
    free(b);
    snprintf(now.note, sizeof now.note, "my note");
    now.enabled = 0;
    b = kt_bk_update_body(&now, &before);
    CHECK_STR(b, "{\"note\":\"my note\",\"enabled\":false}");
    free(b);
    now = before;
    snprintf(now.key, sizeof now.key, "OPENCODE_API_KEY");      /* same key, typed as a bare NAME: no change */
    b = kt_bk_update_body(&now, &before);
    CHECK_STR(b, "{}");
    free(b);
    now.key[0] = '\0';
    now.base_url[0] = '\0';
    b = kt_bk_update_body(&now, &before);
    CHECK_STR(b, "{\"base_url\":null,\"key_ref\":null}");       /* cleared = null */
    free(b);
    kt_bk_form_from(kt_bk_list_get(l, 2), &before);             /* managed gateway: env ref stays as is */
    CHECK_STR(before.port, "4100");
    now = before;
    snprintf(now.port, sizeof now.port, "4105");
    b = kt_bk_update_body(&now, &before);
    CHECK_STR(b, "{\"port\":4105}");
    free(b);
    kt_bk_list_free(l);
}

/* ---------------------------------------------------------------- the presenter's calls */

#define WAIT(cond) \
    do { int t_; for (t_ = 0; t_ < 400 && !(cond); t_++) { \
             kt_presenter_wait_idle(P, 50); fv_pump(&V); if (cond) break; sleep_ms(5); } } while (0)

static void settle(void)
{
    int i;
    for (i = 0; i < 4; i++) {
        kt_presenter_wait_idle(P, 3000);
        sleep_ms(10);
        fv_pump(&V);
    }
}

static void setup(int with_providers)
{
    kt_config cfg;
    fake_reset();
    fake_set("/health", 0, 200, "{\"status\":\"ok\"}");
    fake_set("/kiko/v1/backends", 0, 200, LIST);
    fv_init(&V, &view, NULL);
    if (with_providers) fv_enable_providers(&view);
    memset(&cfg, 0, sizeof cfg);
    cfg.port = 4000;
    cfg.api_token = FAKE_TOKEN;
    cfg.token_source = "env KIKO_API_TOKEN";
    cfg.version = "9.9";
    cfg.poll_interval_ms = 3600000;
    cfg.http = fake_http;
    P = kt_presenter_new(&view, NULL, &cfg);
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

static int has_item(const char *id)
{
    int i;
    for (i = 0; i < V.menu_n; i++)
        if (strcmp(V.menu_ids[i], id) == 0) return 1;
    return 0;
}

static void save_and_wait(const kt_bk_form *now, const kt_bk_form *before)
{
    int n0 = V.npr;
    V.events->on_prov_save(V.events->ctx, now, before);
    WAIT(V.npr > n0);
    CHECK_INT(V.npr, n0 + 1);
    settle();
}

static void open_window(void)
{
    setup(1);
    V.events->on_menu_item(V.events->ctx, KT_ID_PROVIDERS);
    WAIT(V.nprov > 0 && V.prov_rows == 3);
    settle();
}

static void test_open_and_refresh(void)
{
    setup(1);
    CHECK(has_item(KT_ID_PROVIDERS));
    V.events->on_menu_item(V.events->ctx, KT_ID_PROVIDERS);
    WAIT(V.nprov > 0 && V.prov_rows == 3);
    settle();
    CHECK_INT(V.prov_rows, 3);
    CHECK_INT(V.prov_focus, 0);                         /* the reload never steals the focus */
    CHECK_STR(V.prov_status, "3 providers.");
    CHECK(strstr(V.prov_table, "nvidia|provider|FREE|integrate.api.nvidia.com/v1|present|ok 120 ms|3\n") != NULL);
    CHECK(strstr(V.prov_table, "claude-comp|cli_gateway|WORK|127.0.0.1:4100|present|disabled|2") != NULL);
    /* the list shows present / missing only, never a key */
    CHECK(strstr(V.prov_table, "NVIDIA_API_KEY") == NULL);
    /* refresh after kiko changed */
    fake_set("/kiko/v1/backends", 0, 200, "{\"backends\":[]}");
    V.events->on_prov_refresh(V.events->ctx);
    WAIT(V.prov_rows == 0);
    CHECK_INT(V.prov_rows, 0);
    CHECK_STR(V.prov_status, "0 providers.");
    /* kiko is down: the old list stays, the status says why */
    fake_set("/kiko/v1/backends", -1, 0, "");
    V.events->on_prov_refresh(V.events->ctx);
    WAIT(strncmp(V.prov_status, "Providers not loaded", 20) == 0);
    CHECK(strstr(V.prov_status, "kiko is not running") != NULL);
    CHECK_INT(g_api_missing_token, 0);
    CHECK_INT(g_http_on_ui_thread, 0);
    V.events->on_prov_closed(V.events->ctx);
    teardown();
}

static void test_without_providers(void)
{
    setup(0);
    CHECK(!has_item(KT_ID_PROVIDERS));
    V.events->on_menu_item(V.events->ctx, KT_ID_PROVIDERS);   /* ignored: no crash */
    V.events->on_prov_test(V.events->ctx, "nvidia");
    settle();
    CHECK_STR(g_post_log, "");
    teardown();
}

static void test_add_edit(void)
{
    kt_bk_form f, before, now;
    kt_bklist *l = parsed();
    open_window();
    /* invalid: refused at once, nothing sent */
    kt_bk_form_new(&f);
    save_and_wait(&f, NULL);
    CHECK_INT(V.pr_ok, 0);
    CHECK_STR(V.pr_code, "invalid");
    CHECK_STR(V.pr_message, "Not added: Please type a name for the backend.");
    CHECK_STR(g_post_log, "");
    /* a name that exists is refused before sending */
    snprintf(f.name, sizeof f.name, "nvidia");
    snprintf(f.base_url, sizeof f.base_url, "https://x.example.org/v1");
    save_and_wait(&f, NULL);
    CHECK(strstr(V.pr_message, "already exists") != NULL);
    CHECK_STR(g_post_log, "");
    /* add */
    snprintf(f.name, sizeof f.name, "myprov");
    snprintf(f.key, sizeof f.key, "MY_KEY");
    snprintf(f.profile, sizeof f.profile, "FREE");
    fake_set("/kiko/v1/backends", 0, 201, LIST);
    save_and_wait(&f, NULL);
    CHECK_INT(V.pr_kind, KT_PR_SAVE);
    CHECK_INT(V.pr_ok, 1);
    CHECK_STR(V.pr_message, "myprov added.");
    CHECK_STR(g_post_log, "/kiko/v1/backends\n");
    CHECK(strstr(g_last_post_body, "\"key_ref\":\"/free/MY_KEY\"") != NULL);   /* only the reference travels */
    CHECK_STR(V.prov_status, "myprov added.");
    /* from the catalogue */
    kt_bk_form_new(&f);
    snprintf(f.name, sizeof f.name, "groq");
    f.from_catalogue = 1;
    g_post_log[0] = '\0';
    save_and_wait(&f, NULL);
    CHECK_STR(g_last_post_body, "{\"name\":\"groq\",\"from_catalogue\":true}");
    /* kiko refuses: its reason and code come back */
    fake_set("/kiko/v1/backends", 0, 400, "{\"error\":{\"code\":\"bad_url\",\"message\":\"base_url is required\"}}");
    kt_bk_form_new(&f);
    snprintf(f.name, sizeof f.name, "zzz");
    snprintf(f.base_url, sizeof f.base_url, "https://z.example.org/v1");
    save_and_wait(&f, NULL);
    CHECK_INT(V.pr_ok, 0);
    CHECK_STR(V.pr_code, "bad_url");
    CHECK_STR(V.pr_message, "Not added: base_url is required");
    /* edit: only the changed fields; nothing changed = no call */
    fake_set("/kiko/v1/backends", 0, 200, LIST);
    kt_bk_form_from(kt_bk_list_get(l, 1), &before);
    now = before;
    g_post_log[0] = '\0';
    save_and_wait(&now, &before);
    CHECK_INT(V.pr_ok, 1);
    CHECK_STR(V.pr_message, "No changes to save.");
    CHECK_STR(g_post_log, "");
    snprintf(now.note, sizeof now.note, "hello");
    fake_set("/kiko/v1/backends/opencode", 0, 200, "{\"name\":\"opencode\"}");
    save_and_wait(&now, &before);
    CHECK_STR(V.pr_message, "opencode saved.");
    CHECK_STR(g_post_log, "/kiko/v1/backends/opencode\n");
    CHECK_STR(g_last_post_body, "{\"note\":\"hello\"}");
    CHECK_INT(g_api_missing_token, 0);
    CHECK_INT(g_http_on_ui_thread, 0);
    kt_bk_list_free(l);
    teardown();
}

static void test_test_delete_start(void)
{
    int n0;
    open_window();
    /* test: ok, ms, upstream model count */
    fake_set("/kiko/v1/backends/nvidia/test", 0, 200,
             "{\"name\":\"nvidia\",\"ok\":true,\"ms\":88,\"status\":\"ok\",\"error\":null,\"upstream_models\":[\"a\",\"b\",\"c\"]}");
    n0 = V.npr;
    V.events->on_prov_test(V.events->ctx, "nvidia");
    WAIT(V.npr > n0);
    settle();
    CHECK_INT(V.pr_kind, KT_PR_TEST);
    CHECK_INT(V.pr_ok, 1);
    CHECK_INT(V.pr_test_ok, 1);
    CHECK_INT(V.pr_test_ms, 88);
    CHECK_INT(V.pr_upstream, 3);
    CHECK_STR(V.pr_message, "nvidia: ok, 88 ms, 3 models listed by the provider.");
    /* test: the provider fails */
    fake_set("/kiko/v1/backends/opencode/test", 0, 200,
             "{\"name\":\"opencode\",\"ok\":false,\"ms\":5,\"status\":\"auth_failed\",\"error\":\"HTTP 401\",\"upstream_models\":[]}");
    n0 = V.npr;
    V.events->on_prov_test(V.events->ctx, "opencode");
    WAIT(V.npr > n0);
    settle();
    CHECK_INT(V.pr_test_ok, 0);
    CHECK_STR(V.pr_message, "opencode: failed (auth_failed): HTTP 401");
    /* delete: in use -> the view asks, then sends "disable" */
    fake_set("/kiko/v1/backends/nvidia/delete", 0, 409,
             "{\"error\":{\"code\":\"in_use\",\"message\":\"3 models use backend nvidia\"}}");
    n0 = V.npr;
    V.events->on_prov_delete(V.events->ctx, "nvidia", 0);
    WAIT(V.npr > n0);
    settle();
    CHECK_INT(V.pr_ok, 0);
    CHECK_STR(V.pr_code, "in_use");
    CHECK_STR(V.pr_message, "3 models use backend nvidia");
    CHECK_STR(g_last_post_body, "{}");
    fake_set("/kiko/v1/backends/nvidia/delete", 0, 200, "{\"name\":\"nvidia\",\"deleted\":true}");
    n0 = V.npr;
    V.events->on_prov_delete(V.events->ctx, "nvidia", 1);
    WAIT(V.npr > n0);
    settle();
    CHECK_INT(V.pr_ok, 1);
    CHECK_STR(V.pr_message, "nvidia deleted; its models are disabled.");
    CHECK_STR(g_last_post_body, "{\"models\":\"disable\"}");
    /* a running managed backend must be stopped first */
    fake_set("/kiko/v1/backends/claude-comp/delete", 0, 409,
             "{\"error\":{\"code\":\"backend_running\",\"message\":\"stop backend claude-comp first\"}}");
    n0 = V.npr;
    V.events->on_prov_delete(V.events->ctx, "claude-comp", 0);
    WAIT(V.npr > n0);
    CHECK_STR(V.pr_code, "backend_running");
    CHECK(strstr(V.pr_message, "Stop the backend first") != NULL);
    /* start / stop */
    fake_set("/kiko/v1/backends/claude-comp/start", 0, 200, "{\"name\":\"claude-comp\",\"pid\":777,\"running\":true}");
    n0 = V.npr;
    V.events->on_prov_action(V.events->ctx, "claude-comp", 1);
    WAIT(V.npr > n0);
    settle();
    CHECK_INT(V.pr_kind, KT_PR_START);
    CHECK_STR(V.pr_message, "claude-comp started (process 777).");
    fake_set("/kiko/v1/backends/nvidia/stop", 0, 409, "{\"error\":{\"code\":\"not_managed\",\"message\":\"x\"}}");
    n0 = V.npr;
    V.events->on_prov_action(V.events->ctx, "nvidia", 0);
    WAIT(V.npr > n0);
    CHECK_INT(V.pr_kind, KT_PR_STOP);
    CHECK_STR(V.pr_code, "not_managed");
    CHECK_STR(V.pr_message, "nvidia is not managed by kiko: it has no Start / Stop.");
    /* a bad name never reaches the network */
    g_post_log[0] = '\0';
    n0 = V.npr;
    V.events->on_prov_delete(V.events->ctx, "../x", 0);
    WAIT(V.npr > n0);
    CHECK_STR(g_post_log, "");
    /* 401: the token source is named */
    fake_set("/kiko/v1/backends/nvidia/test", 0, 401, "{}");
    n0 = V.npr;
    V.events->on_prov_test(V.events->ctx, "nvidia");
    WAIT(V.npr > n0);
    CHECK(strstr(V.pr_message, "refused the token (token source: env KIKO_API_TOKEN)") != NULL);
    CHECK_INT(g_api_missing_token, 0);
    CHECK_INT(g_http_on_ui_thread, 0);
    teardown();
}


/* ---------------------------------------------------------------- review fixes: UTF-8 notes, port, kinds, keys */

static kt_bklist *one_backend(const char *kind, const char *note)
{
    char js[3000];
    kt_json *j;
    kt_bklist *l;
    snprintf(js, sizeof js, "[{\"name\":\"nb\",\"kind\":\"%s\",\"base_url\":\"https://api.example.org/v1\","
             "\"enabled\":true,\"confidential_ok\":true,\"note\":\"%s\"}]", kind, note);
    j = kt_json_parse(js, strlen(js));
    l = kt_bk_list_parse(j);
    kt_json_free(j);
    return l;
}

static void repeat(char *dst, const char *unit, int n)
{
    int i;
    dst[0] = '\0';
    for (i = 0; i < n; i++) strcat(dst, unit);
}

static void test_utf8_note(void)
{
    char note[2200], small[4];
    kt_bklist *l;
    kt_bk_form before, now;
    char err[200], *b;
    repeat(note, "\xD0\xB4", 300);                          /* 300 Cyrillic letters = 600 bytes */
    l = one_backend("openai_compat", note);
    kt_bk_form_from(kt_bk_list_get(l, 0), &before);
    CHECK_INT((long)strlen(before.note), 600);              /* not cut at 511 bytes */
    CHECK_INT((long)kt_bk_chars(before.note), 300);
    now = before;
    now.enabled = 0;
    CHECK_INT(kt_bk_validate(&now, NULL, err, sizeof err), KT_BK_OK);     /* an unrelated edit still saves */
    b = kt_bk_update_body(&now, &before);
    CHECK_STR(b, "{\"enabled\":false}");                     /* the note is not resent, not damaged */
    free(b);
    kt_bk_list_free(l);
    repeat(now.note, "\xD0\xB4", 500);
    CHECK_INT(kt_bk_validate(&now, NULL, err, sizeof err), KT_BK_OK);     /* 500 characters: the limit */
    repeat(now.note, "\xD0\xB4", 501);
    CHECK_INT(kt_bk_validate(&now, NULL, err, sizeof err), KT_BK_F_NOTE);
    CHECK(strstr(err, "at most 500 characters") != NULL);
    /* a copy that does not fit is cut on a character boundary */
    kt_bk_copy(small, sizeof small, "\xD0\xB4\xD0\xB4");   /* 4 bytes into 4 (3 usable): one letter */
    CHECK_STR(small, "\xD0\xB4");
    kt_bk_copy(small, sizeof small, "ab\xD0\xB4");           /* the letter would end at byte 4: dropped whole */
    CHECK_STR(small, "ab");
}

static void test_port_kind_keys(void)
{
    kt_bk_form f;
    kt_bklist *l;
    char err[300], *b;
    valid_new(&f);
    snprintf(f.port, sizeof f.port, "12x");
    CHECK_INT(bad(&f, NULL, "port must be a number"), KT_BK_F_PORT);     /* not managed: still a number */
    snprintf(f.port, sizeof f.port, "4100");
    CHECK_INT(bad(&f, NULL, NULL), KT_BK_OK);
    /* an unknown kind (a newer kiko) is kept on Edit, not turned into "provider" */
    l = one_backend("future_kind", "");
    kt_bk_form_from(kt_bk_list_get(l, 0), &f);
    CHECK_INT(kt_bk_validate(&f, NULL, err, sizeof err), KT_BK_OK);
    {
        kt_bk_form before = f;
        snprintf(f.note, sizeof f.note, "x");
        b = kt_bk_update_body(&f, &before);
        CHECK_STR(b, "{\"note\":\"x\"}");
        free(b);
    }
    kt_bk_list_free(l);
    /* keystore:/work/NAME is a path reference of profile work */
    valid_new(&f);
    snprintf(f.profile, sizeof f.profile, "WORK");
    snprintf(f.key, sizeof f.key, "keystore:/work/MY_KEY");
    CHECK_INT(bad(&f, NULL, NULL), KT_BK_OK);
    snprintf(f.profile, sizeof f.profile, "FREE");
    CHECK_INT(bad(&f, NULL, "names profile work"), KT_BK_F_KEY);
    /* a long status error is cut on a character boundary in the table */
    {
        char js[900], cell[80], cyr[300];
        kt_json *j;
        kt_bklist *bl;
        repeat(cyr, "\xD0\xB4", 100);
        snprintf(js, sizeof js, "[{\"name\":\"nb\",\"kind\":\"openai_compat\",\"enabled\":true,\"status\":\"down\","
                 "\"status_error\":\"%s\"}]", cyr);
        j = kt_json_parse(js, strlen(js));
        bl = kt_bk_list_parse(j);
        kt_json_free(j);
        kt_bk_cell(kt_bk_list_get(bl, 0), 5, cell, sizeof cell);
        CHECK_INT((long)((strlen(cell) - strlen("down: ")) % 2), 0);     /* whole letters only */
        kt_bk_list_free(bl);
    }
}

static void test_busy_refusal(void)
{
    kt_bk_form f;
    int n0;
    open_window();
    valid_new(&f);
    fake_set("/kiko/v1/backends", 0, 201, LIST);
    n0 = V.npr;
    V.events->on_prov_save(V.events->ctx, &f, NULL);       /* starts a call: the presenter is busy ... */
    V.events->on_prov_test(V.events->ctx, "nvidia");       /* ... so this one is refused at once */
    CHECK_INT(V.npr, n0 + 1);
    CHECK_STR(V.pr_code, "busy");
    CHECK_INT(V.pr_ok, 0);
    WAIT(V.npr > n0 + 1);
    settle();
    CHECK_STR(V.pr_message, "myprov added.");
    teardown();
}

int main(void)
{
    kt_mutex_init(&g_http_mu);
    test_list_and_cells();
    test_validate();
    test_bodies();
    test_open_and_refresh();
    test_without_providers();
    test_add_edit();
    test_test_delete_start();
    test_utf8_note();
    test_port_kind_keys();
    test_busy_refusal();
    KT_TEST_DONE();
}
