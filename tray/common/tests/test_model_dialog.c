/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-opus-5-5
 * Tests of the Add / Edit / Delete model dialog: the form (kt_model_form.c: fill, checks, bodies, search) and the
 * presenter's calls (kt_model_ops.c through the presenter, with the fake view and fake HTTP backend).
 */
#include "fake_view.h"
#include "kt_json.h"
#include "kt_model_form.h"
#include "kt_test.h"

static fake_view V;
static kt_view   view;
static kt_presenter *P;

static const char *MODELS =
    "{\"models\":["
    "{\"name\":\"nemo\",\"class\":\"CODER\",\"roles\":[\"CODER\",\"EYES\"],\"enabled\":true,\"status\":\"ok\","
    "\"context_window\":128000,\"max_output\":8000,\"backend\":\"nvidia\",\"upstream_model\":\"nvidia/nemotron\","
    "\"profile\":\"FREE\",\"key_ref\":\"/free/NVIDIA_API_KEY\",\"own_key_ref\":\"/free/NVIDIA_API_KEY\","
    "\"key_present\":true},"
    "{\"name\":\"opus\",\"class\":\"OPUS\",\"roles\":[\"OPUS\"],\"enabled\":false,\"status\":\"unknown\","
    "\"context_window\":null,\"max_output\":null,\"backend\":\"claude-comp\",\"upstream_model\":\"opus\","
    "\"profile\":\"WORK\",\"key_ref\":\"env:CGW_TOKEN\",\"own_key_ref\":null,\"key_present\":true}]}";
static const char *CLASSES =
    "{\"classes\":[{\"name\":\"OPUS\"},{\"name\":\"SONNET\"},{\"name\":\"CODER\"},{\"name\":\"EYES\"}]}";
static const char *BACKENDS =
    "{\"backends\":[{\"name\":\"claude-comp\",\"profile\":\"WORK\",\"key_ref\":\"env:CGW_TOKEN\",\"key_present\":true},"
    "{\"name\":\"nvidia\",\"profile\":\"FREE\",\"key_ref\":\"/free/NVIDIA_API_KEY\",\"key_present\":false},"
    "{\"name\":\"openai\",\"profile\":null,\"key_ref\":\"OPENAI_API_KEY\",\"key_present\":false}]}";

static kt_json *J(const char *s) { return kt_json_parse(s, strlen(s)); }

static kt_edit *loaded(void)
{
    kt_edit *e = kt_edit_new();
    kt_json *m = J(MODELS), *c = J(CLASSES), *b = J(BACKENDS);
    CHECK_INT(kt_edit_load(e, kt_json_get(m, "models"), kt_json_get(c, "classes")), 0);
    CHECK_INT(kt_edit_set_backends(e, kt_json_get(b, "backends")), 0);
    kt_json_free(m);
    kt_json_free(c);
    kt_json_free(b);
    return e;
}

/* ---------------------------------------------------------------- the form */

static void test_fill_and_backends(void)
{
    kt_edit *e = loaded();
    kt_model_form f;
    kt_mf_backend b[8];
    CHECK_INT(kt_mf_from_edit(e, 0, &f), 0);
    CHECK_STR(f.orig, "nemo");
    CHECK_STR(f.alias, "nemo");
    CHECK_STR(f.upstream, "nvidia/nemotron");
    CHECK_STR(f.backend, "nvidia");
    CHECK_STR(f.profile, "FREE");
    CHECK_STR(f.key_name, "NVIDIA_API_KEY");
    CHECK_STR(f.context, "128000");
    CHECK_STR(f.maxout, "8000");
    CHECK_STR(f.roles, "CODER,EYES");
    CHECK_INT(f.enabled, 1);
    CHECK_INT(f.ping, 1);
    CHECK_INT(kt_mf_from_edit(e, 1, &f), 0);
    CHECK_STR(f.key_name, "");                  /* own_key_ref null: the backend's key */
    CHECK_STR(f.context, "");
    CHECK_INT(f.enabled, 0);
    CHECK_INT(kt_mf_from_edit(e, 7, &f), -1);
    CHECK_INT(kt_mf_backends(e, b, 8), 3);
    CHECK_STR(b[1].name, "nvidia");
    CHECK_STR(b[1].profile, "FREE");
    CHECK_STR(b[1].key_name, "NVIDIA_API_KEY");
    CHECK_INT(b[1].key_present, 0);
    CHECK_STR(b[2].profile, "");
    CHECK_INT(kt_mf_backends(e, b, 2), 2);
    kt_mf_new(&f);
    CHECK_STR(f.roles, "SONNET");
    CHECK_INT(f.enabled, 1);
    kt_edit_free(e);
}

static void test_tokens_and_key_names(void)
{
    long long v;
    char err[200], ref[96];
    kt_model_form f;
    CHECK_INT(kt_mf_parse_tokens("", &v), 0); CHECK_INT(v, 0);
    CHECK_INT(kt_mf_parse_tokens(" 128000 ", &v), 0); CHECK_INT(v, 128000);
    CHECK_INT(kt_mf_parse_tokens("128 000", &v), 0); CHECK_INT(v, 128000);
    CHECK_INT(kt_mf_parse_tokens("128k", &v), 0); CHECK_INT(v, 128000);
    CHECK_INT(kt_mf_parse_tokens("1M", &v), 0); CHECK_INT(v, 1000000);
    CHECK_INT(kt_mf_parse_tokens("1.5m", &v), 0); CHECK_INT(v, 1500000);
    CHECK_INT(kt_mf_parse_tokens("1.5", &v), -1);
    CHECK_INT(kt_mf_parse_tokens("-5", &v), -1);
    CHECK_INT(kt_mf_parse_tokens("0", &v), -1);
    CHECK_INT(kt_mf_parse_tokens("abc", &v), -1);
    CHECK_INT(kt_mf_parse_tokens("k", &v), -1);
    CHECK_INT(kt_mf_parse_tokens("999M", &v), -1);           /* above 100M: a typing error */
    CHECK_INT(kt_mf_check_key_name("", err, sizeof err), 0);
    CHECK_INT(kt_mf_check_key_name("NVIDIA_API_KEY", err, sizeof err), 0);
    CHECK_INT(kt_mf_check_key_name("nvapi-ABCDEF0123456789", err, sizeof err), -1);
    CHECK(strstr(err, "Never paste the key") != NULL);
    CHECK(strstr(err, "nvapi") == NULL);                       /* never repeats the text */
    CHECK_INT(kt_mf_check_key_name("1ABC", err, sizeof err), -1);
    CHECK_STR(kt_mf_ref_name("/free/NVIDIA_API_KEY"), "NVIDIA_API_KEY");
    CHECK_STR(kt_mf_ref_name("keystore:/work/X"), "X");
    CHECK_STR(kt_mf_ref_name("env:CGW_TOKEN"), "CGW_TOKEN");
    CHECK_STR(kt_mf_ref_name("PLAIN"), "PLAIN");
    CHECK_STR(kt_mf_ref_name(NULL), "");
    kt_mf_new(&f);
    snprintf(f.key_name, sizeof f.key_name, "GROQ_API_KEY");
    snprintf(f.profile, sizeof f.profile, "FREE");
    kt_mf_key_ref(&f, ref, sizeof ref);
    CHECK_STR(ref, "/free/GROQ_API_KEY");
    f.profile[0] = '\0';
    kt_mf_key_ref(&f, ref, sizeof ref);
    CHECK_STR(ref, "GROQ_API_KEY");
    f.key_name[0] = '\0';
    kt_mf_key_ref(&f, ref, sizeof ref);
    CHECK_STR(ref, "");
}

static void valid_new(kt_model_form *f)
{
    kt_mf_new(f);
    snprintf(f->alias, sizeof f->alias, "groq-llama");
    snprintf(f->upstream, sizeof f->upstream, "llama-3.3-70b");
    snprintf(f->backend, sizeof f->backend, "groq");
}

static void test_validate(void)
{
    kt_edit *e = loaded();
    kt_model_form f;
    char err[300];
    valid_new(&f);
    CHECK_INT(kt_mf_validate(&f, e, err, sizeof err), KT_MF_OK);
    CHECK_STR(err, "");
    f.alias[0] = '\0';
    CHECK_INT(kt_mf_validate(&f, e, err, sizeof err), KT_MF_F_ALIAS);
    CHECK_STR(err, "Please type a name for the model.");
    snprintf(f.alias, sizeof f.alias, "my model");
    CHECK_INT(kt_mf_validate(&f, e, err, sizeof err), KT_MF_F_ALIAS);
    snprintf(f.alias, sizeof f.alias, "a/b");
    CHECK_INT(kt_mf_validate(&f, e, err, sizeof err), KT_MF_F_ALIAS);
    snprintf(f.alias, sizeof f.alias, "nemo");                  /* taken by another model */
    CHECK_INT(kt_mf_validate(&f, e, err, sizeof err), KT_MF_F_ALIAS);
    CHECK_STR(err, "A model called nemo already exists. Please choose another name.");
    snprintf(f.orig, sizeof f.orig, "nemo");                    /* editing nemo itself: fine */
    CHECK_INT(kt_mf_validate(&f, e, err, sizeof err), KT_MF_OK);
    valid_new(&f);
    f.upstream[0] = '\0';
    CHECK_INT(kt_mf_validate(&f, e, err, sizeof err), KT_MF_F_UPSTREAM);
    snprintf(f.upstream, sizeof f.upstream, "llama 3");
    CHECK_INT(kt_mf_validate(&f, e, err, sizeof err), KT_MF_F_UPSTREAM);
    valid_new(&f);
    f.backend[0] = '\0';
    CHECK_INT(kt_mf_validate(&f, e, err, sizeof err), KT_MF_F_BACKEND);
    CHECK_STR(err, "Please choose a backend.");
    valid_new(&f);
    snprintf(f.key_name, sizeof f.key_name, "gsk_live-SECRET");
    CHECK_INT(kt_mf_validate(&f, e, err, sizeof err), KT_MF_F_KEY);
    valid_new(&f);
    snprintf(f.context, sizeof f.context, "lots");
    CHECK_INT(kt_mf_validate(&f, e, err, sizeof err), KT_MF_F_CONTEXT);
    snprintf(f.context, sizeof f.context, "8k");
    snprintf(f.maxout, sizeof f.maxout, "16k");
    CHECK_INT(kt_mf_validate(&f, e, err, sizeof err), KT_MF_F_MAXOUT);
    CHECK_STR(err, "Max out cannot be larger than Context.");
    valid_new(&f);
    f.roles[0] = '\0';
    CHECK_INT(kt_mf_validate(&f, e, err, sizeof err), KT_MF_F_ROLES);
    CHECK_INT(kt_mf_validate(&f, NULL, NULL, 0), KT_MF_F_ROLES);   /* no buffer, no editor: still safe */
    kt_edit_free(e);
}

static void test_roles(void)
{
    static const char *const classes[] = { "OPUS", "SONNET", "CODER", "EYES" };
    unsigned char ticks[4] = { 0, 0, 1, 1 };
    kt_model_form f;
    char prim[32];
    kt_mf_new(&f);
    snprintf(f.roles, sizeof f.roles, "EYES,CODER");
    CHECK(kt_mf_has_role(&f, "EYES") && kt_mf_has_role(&f, "CODER") && !kt_mf_has_role(&f, "OPUS"));
    CHECK(!kt_mf_has_role(&f, "EYE"));
    kt_mf_primary(&f, prim, sizeof prim);
    CHECK_STR(prim, "EYES");
    ticks[0] = 1;                                           /* + OPUS: the primary EYES stays first */
    CHECK_INT(kt_mf_set_roles(&f, classes, ticks, 4), 0);
    CHECK_STR(f.roles, "EYES,OPUS,CODER");
    ticks[3] = 0;                                           /* EYES off: the first ticked becomes primary */
    CHECK_INT(kt_mf_set_roles(&f, classes, ticks, 4), 0);
    CHECK_STR(f.roles, "OPUS,CODER");
    memset(ticks, 0, sizeof ticks);
    CHECK_INT(kt_mf_set_roles(&f, classes, ticks, 4), -1);
    CHECK_STR(f.roles, "");
}

static void test_bodies(void)
{
    kt_edit *e = loaded();
    kt_model_form a, b;
    char *s;
    int rt = -1;
    valid_new(&a);
    snprintf(a.profile, sizeof a.profile, "FREE");
    snprintf(a.key_name, sizeof a.key_name, "GROQ_API_KEY");
    snprintf(a.context, sizeof a.context, "128k");
    snprintf(a.roles, sizeof a.roles, "CODER,EYES");
    s = kt_mf_create_body(&a);
    CHECK_STR(s, "{\"alias\":\"groq-llama\",\"backend\":\"groq\",\"upstream_model\":\"llama-3.3-70b\","
                 "\"roles\":[\"CODER\",\"EYES\"],\"context_window\":128000,\"key_ref\":\"/free/GROQ_API_KEY\"}");
    free(s);
    snprintf(a.alias, sizeof a.alias, "quote\"me");             /* escaped, never breaks the JSON */
    s = kt_mf_create_body(&a);
    CHECK(s && strstr(s, "\"quote\\\"me\"") != NULL);
    free(s);
    /* update: nothing changed -> {} */
    CHECK_INT(kt_mf_from_edit(e, 0, &a), 0);
    b = a;
    s = kt_mf_update_body(&b, &a, &rt);
    CHECK_STR(s, "{}");
    CHECK_INT(rt, 0);
    free(s);
    /* rename + context cleared + max out changed + disabled */
    snprintf(b.alias, sizeof b.alias, "nemo2");
    b.context[0] = '\0';
    snprintf(b.maxout, sizeof b.maxout, "4k");
    b.enabled = 0;
    s = kt_mf_update_body(&b, &a, &rt);
    CHECK_STR(s, "{\"alias\":\"nemo2\",\"context_window\":null,\"max_output\":4000,\"enabled\":false}");
    free(s);
    /* moved to another backend: the key NAME is sent again with the new profile */
    b = a;
    snprintf(b.backend, sizeof b.backend, "openai");
    b.profile[0] = '\0';
    s = kt_mf_update_body(&b, &a, &rt);
    CHECK_STR(s, "{\"backend\":\"openai\",\"key_ref\":\"NVIDIA_API_KEY\"}");
    CHECK_INT(rt, 1);
    free(s);
    /* key cleared: "" = the backend's key; roles changed */
    b = a;
    b.key_name[0] = '\0';
    snprintf(b.roles, sizeof b.roles, "EYES");
    s = kt_mf_update_body(&b, &a, &rt);
    CHECK_STR(s, "{\"key_ref\":\"\",\"roles\":[\"EYES\"]}");
    free(s);
    /* enabling is never in the body (kiko pings first through .../enabled) */
    CHECK_INT(kt_mf_from_edit(e, 1, &a), 0);
    b = a;
    b.enabled = 1;
    s = kt_mf_update_body(&b, &a, &rt);
    CHECK_STR(s, "{}");
    free(s);
    snprintf(b.context, sizeof b.context, "junk");
    CHECK(kt_mf_update_body(&b, &a, &rt) == NULL);
    kt_edit_free(e);
}

static void test_search(void)
{
    kt_edit *e = loaded();
    kt_model_form f;
    CHECK_INT(kt_mf_from_edit(e, 0, &f), 0);
    CHECK(kt_mf_matches(&f, ""));
    CHECK(kt_mf_matches(&f, "  "));
    CHECK(kt_mf_matches(&f, "NEMO"));                  /* name, any case */
    CHECK(kt_mf_matches(&f, "nemotron"));              /* upstream id */
    CHECK(kt_mf_matches(&f, "eyes"));                  /* role */
    CHECK(kt_mf_matches(&f, " nvidia "));              /* backend, trimmed */
    CHECK(!kt_mf_matches(&f, "opus"));
    kt_edit_free(e);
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

static void setup(int with_model_done)
{
    kt_config cfg;
    fake_reset();
    fake_set("/health", 0, 200, "{\"status\":\"ok\"}");
    fake_set("/kiko/v1/models", 0, 200, MODELS);
    fake_set("/kiko/v1/classes", 0, 200, CLASSES);
    fake_set("/kiko/v1/backends", 0, 200, BACKENDS);
    fv_init(&V, &view, NULL);
    fv_enable_edit(&view);
    if (with_model_done) fv_enable_model(&view);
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
    V.events->on_menu_item(V.events->ctx, KT_ID_MODELS);
    WAIT(V.nedit > 0 && V.edit_rows == 2);
    settle();
}

static void teardown(void)
{
    kt_presenter_stop(P);
    kt_presenter_wait_idle(P, 3000);
    fv_pump(&V);
    kt_presenter_free(P);
    P = NULL;
}

static void save_and_wait(const kt_model_form *now, const kt_model_form *before)
{
    int n0 = V.nmodel;
    V.events->on_model_save(V.events->ctx, now, before);
    WAIT(V.nmodel > n0);
    CHECK_INT(V.nmodel, n0 + 1);
    settle();
}

static void test_add_flow(void)
{
    kt_model_form f;
    setup(1);
    /* invalid: refused at once, nothing sent */
    kt_mf_new(&f);
    save_and_wait(&f, NULL);
    CHECK_INT(V.mr_ok, 0);
    CHECK_STR(V.mr_message, "Please type a name for the model.");
    CHECK_STR(g_post_log, "");
    /* add + switch on (kiko pings first) */
    valid_new(&f);
    snprintf(f.profile, sizeof f.profile, "FREE");
    snprintf(f.key_name, sizeof f.key_name, "GROQ_API_KEY");
    fake_set("/kiko/v1/models", 0, 201, "{\"name\":\"groq-llama\",\"enabled\":false}");
    fake_set("/kiko/v1/models/groq-llama/enabled", 0, 200, "{\"name\":\"groq-llama\",\"enabled\":true}");
    save_and_wait(&f, NULL);
    CHECK_INT(V.mr_kind, KT_MR_SAVE);
    CHECK_INT(V.mr_ok, 1);
    CHECK_STR(V.mr_name, "groq-llama");
    CHECK_STR(V.mr_message, "groq-llama added and switched on (it answered the test).");
    CHECK_STR(g_post_log, "/kiko/v1/models\n/kiko/v1/models/groq-llama/enabled\n");
    CHECK_STR(V.edit_status, "groq-llama added and switched on (it answered the test).");
    /* the enable ping fails: saved, but off, with kiko's reason */
    g_post_log[0] = '\0';
    fake_set("/kiko/v1/models/groq-llama/enabled", 0, 409,
             "{\"error\":{\"code\":\"ping_failed\",\"message\":\"groq-llama did not answer a test request\"}}");
    save_and_wait(&f, NULL);
    CHECK_INT(V.mr_ok, 1);
    CHECK_STR(V.mr_message, "groq-llama added, but it stays switched off: groq-llama did not answer a test request.");
    /* not enabled, ping after save */
    g_post_log[0] = '\0';
    f.enabled = 0;
    fake_set("/kiko/v1/models/groq-llama/ping", 0, 200, "{\"name\":\"groq-llama\",\"ok\":true,\"ms\":250}");
    save_and_wait(&f, NULL);
    CHECK_STR(V.mr_message, "groq-llama added. Ping ok, 250 ms.");
    CHECK_STR(g_post_log, "/kiko/v1/models\n/kiko/v1/models/groq-llama/ping\n");
    /* the server refuses: the dialog gets kiko's reason and the code */
    fake_set("/kiko/v1/models", 0, 409, "{\"error\":{\"code\":\"exists\",\"message\":\"model groq-llama already exists\"}}");
    save_and_wait(&f, NULL);
    CHECK_INT(V.mr_ok, 0);
    CHECK_STR(V.mr_code, "exists");
    CHECK_STR(V.mr_message, "Not added: model groq-llama already exists.");
    CHECK(strstr(g_last_post_body, "GROQ_API_KEY") != NULL);   /* only the NAME travels */
    CHECK_INT(g_api_missing_token, 0);
    CHECK_INT(g_http_on_ui_thread, 0);
    teardown();
}

static void test_edit_flow(void)
{
    kt_model_form a, b;
    setup(1);
    a.orig[0] = '\0';
    {
        /* the form as the view would build it from the listed row */
        kt_edit *e = loaded();
        CHECK_INT(kt_mf_from_edit(e, 1, &a), 0);
        kt_edit_free(e);
    }
    b = a;
    b.ping = 0;
    save_and_wait(&b, &a);                                     /* nothing changed: nothing sent */
    CHECK_INT(V.mr_ok, 1);
    CHECK_STR(V.mr_message, "No changes to save.");
    CHECK_STR(g_post_log, "");
    /* rename + switch on: update first, then enable under the NEW name */
    snprintf(b.alias, sizeof b.alias, "opus-x");
    b.enabled = 1;
    fake_set("/kiko/v1/models/opus", 0, 200, "{\"name\":\"opus-x\"}");
    fake_set("/kiko/v1/models/opus-x/enabled", 0, 200, "{\"name\":\"opus-x\",\"enabled\":true}");
    save_and_wait(&b, &a);
    CHECK_STR(g_post_log, "/kiko/v1/models/opus\n/kiko/v1/models/opus-x/enabled\n");
    CHECK_STR(V.mr_message, "opus-x saved and switched on (it answered the test).");
    /* unsaved table edits block the dialog (they would be lost or mixed) */
    V.events->on_edit_enabled(V.events->ctx, 0, 0);
    save_and_wait(&b, &a);
    CHECK_INT(V.mr_ok, 0);
    CHECK(strstr(V.mr_message, "First save or cancel the changes in the table") != NULL);
    V.events->on_edit_cancel(V.events->ctx);
    teardown();
}

static void test_delete_and_key(void)
{
    int n0;
    setup(1);
    fake_set("/kiko/v1/models/nemo/delete", 0, 409,
             "{\"error\":{\"code\":\"last_of_role\",\"message\":\"nemo is the last enabled model with the role CODER\"}}");
    n0 = V.nmodel;
    V.events->on_model_delete(V.events->ctx, "nemo", 0);
    WAIT(V.nmodel > n0);
    CHECK_INT(V.mr_kind, KT_MR_DELETE);
    CHECK_INT(V.mr_ok, 0);
    CHECK_STR(V.mr_code, "last_of_role");
    CHECK_STR(g_last_post_body, "{}");
    CHECK(strstr(V.edit_status, "last enabled") == NULL);     /* the view asks again; the status line stays */
    fake_set("/kiko/v1/models/nemo/delete", 0, 200, "{\"name\":\"nemo\",\"deleted\":true}");
    n0 = V.nmodel;
    V.events->on_model_delete(V.events->ctx, "nemo", 1);
    WAIT(V.nmodel > n0);
    CHECK_INT(V.mr_ok, 1);
    CHECK_STR(g_last_post_body, "{\"force\":true}");
    CHECK_STR(V.mr_message, "nemo deleted.");
    CHECK_STR(V.edit_status, "nemo deleted.");
    settle();
    /* key check: GET key_status with the reference; present comes back */
    fake_set("/kiko/v1/key_status?ref=/free/NVIDIA_API_KEY", 0, 200,
             "{\"key_ref\":\"/free/NVIDIA_API_KEY\",\"present\":true,\"legacy\":false}");
    n0 = V.nmodel;
    V.events->on_model_key_check(V.events->ctx, "/free/NVIDIA_API_KEY");
    WAIT(V.nmodel > n0);
    CHECK_INT(V.mr_kind, KT_MR_KEY);
    CHECK_INT(V.mr_ok, 1);
    CHECK_INT(V.mr_present, 1);
    CHECK_STR(V.mr_ref, "/free/NVIDIA_API_KEY");
    n0 = V.nmodel;
    V.events->on_model_key_check(V.events->ctx, "bad ref&x=1");       /* never put into a URL */
    WAIT(V.nmodel > n0);
    CHECK_INT(V.mr_ok, 0);
    CHECK(strstr(g_post_log, "bad") == NULL);
    /* kiko not running */
    fake_set("/kiko/v1/models/opus/delete", KT_HTTP_ERR_CONNECT, 0, "");
    n0 = V.nmodel;
    V.events->on_model_delete(V.events->ctx, "opus", 0);
    WAIT(V.nmodel > n0);
    CHECK(strstr(V.mr_message, "kiko is not running") != NULL);
    CHECK_INT(g_api_missing_token, 0);
    CHECK_INT(g_http_on_ui_thread, 0);
    teardown();
}

static void test_without_model_done(void)
{
    kt_model_form f;
    setup(0);                                                  /* an older view: the events do nothing */
    valid_new(&f);
    V.events->on_model_save(V.events->ctx, &f, NULL);
    V.events->on_model_delete(V.events->ctx, "nemo", 1);
    settle();
    CHECK_STR(g_post_log, "");
    CHECK_INT(V.nmodel, 0);
    teardown();
}

int main(void)
{
    kt_mutex_init(&g_http_mu);
    test_fill_and_backends();
    test_tokens_and_key_names();
    test_validate();
    test_roles();
    test_bodies();
    test_search();
    test_add_flow();
    test_edit_flow();
    test_delete_and_key();
    test_without_model_done();
    KT_TEST_DONE();
}
