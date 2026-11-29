/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5, claude-opus-5-5
 * Tests of the shared "Edit models" logic (kt_edit.c): dirty state, role rules, save plan, put-back.
 */
#include <stdlib.h>
#include <string.h>

#include "kt_edit.h"
#include "kt_json.h"
#include "kt_util.h"
#include "kt_test.h"

static const char *MODELS =
    "{\"models\":["
    "{\"name\":\"opus\",\"class\":\"OPUS\",\"roles\":[\"OPUS\",\"CODER\",\"EYES\"],\"enabled\":true,\"status\":\"ok\","
    "\"context_window\":1000000,\"max_output\":64000},"
    "{\"name\":\"haiku\",\"class\":\"HAIKU\",\"roles\":[\"HAIKU\"],\"enabled\":false,\"status\":\"unknown\","
    "\"context_window\":null,\"max_output\":null},"
    "{\"name\":\"bad/name\",\"class\":\"OPUS\",\"roles\":[\"OPUS\"],\"enabled\":true},"
    "{\"name\":\"qwen\",\"class\":\"SONNET\",\"roles\":[\"SONNET\",\"WEIRD\"],\"enabled\":true}"
    "]}";
static const char *CLASSES =
    "{\"classes\":[{\"name\":\"OPUS\"},{\"name\":\"SONNET\"},{\"name\":\"HAIKU\"},{\"name\":\"CODER\"},{\"name\":\"EYES\"},"
    "{\"name\":\"bad class\"}]}";

static kt_json *J(const char *s) { return kt_json_parse(s, strlen(s)); }

static kt_edit *loaded(void)
{
    kt_edit *e = kt_edit_new();
    kt_json *m = J(MODELS), *c = J(CLASSES);
    CHECK(e != NULL);
    CHECK_INT(kt_edit_load(e, kt_json_get(m, "models"), kt_json_get(c, "classes")), 0);
    kt_json_free(m);
    kt_json_free(c);
    return e;
}

static int cls(const kt_edit *e, const char *name)
{
    int i;
    for (i = 0; i < kt_edit_nclasses(e); i++)
        if (strcmp(kt_edit_class_name(e, i), name) == 0) return i;
    return -1;
}

static void test_load(void)
{
    kt_edit *e = loaded();
    CHECK_INT(kt_edit_nmodels(e), 3);                 /* "bad/name" is dropped */
    CHECK_STR(kt_edit_model_name(e, 0), "opus");
    CHECK_STR(kt_edit_model_name(e, 1), "haiku");
    CHECK_STR(kt_edit_model_name(e, 2), "qwen");
    CHECK_INT(kt_edit_nclasses(e), 6);                /* 5 valid classes + WEIRD from a model; "bad class" dropped */
    CHECK(cls(e, "WEIRD") >= 0);
    CHECK_STR(kt_edit_roles_text(e, 0), "OPUS, CODER, EYES");   /* primary first, rest in CLASS order (CODER < EYES) */
    CHECK_STR(kt_edit_roles_text(e, 1), "HAIKU");
    CHECK_STR(kt_edit_roles_text(e, 2), "SONNET, WEIRD");
    CHECK_INT(kt_edit_enabled(e, 0), 1);
    CHECK_INT(kt_edit_enabled(e, 1), 0);
    CHECK_STR(kt_edit_model_context(e, 0), "1M");
    CHECK_STR(kt_edit_model_maxout(e, 0), "64k");
    CHECK_STR(kt_edit_model_context(e, 1), "?");
    CHECK_INT(kt_edit_dirty_count(e), 0);
    CHECK(kt_edit_is_primary(e, 0, cls(e, "OPUS")));
    CHECK(!kt_edit_is_primary(e, 0, cls(e, "EYES")));
    CHECK(kt_edit_has_role(e, 0, cls(e, "EYES")));
    CHECK(!kt_edit_has_role(e, 1, cls(e, "EYES")));
    kt_edit_free(e);
}

static void test_roles_rules(void)
{
    kt_edit *e = loaded();
    int opus = cls(e, "OPUS"), eyes = cls(e, "EYES"), coder = cls(e, "CODER"), haiku = cls(e, "HAIKU");

    /* untick the primary: the first remaining STORED role becomes primary */
    CHECK_INT(kt_edit_set_role(e, 0, opus, 0), 0);
    CHECK_STR(kt_edit_roles_text(e, 0), "CODER, EYES");
    CHECK(kt_edit_row_dirty(e, 0));
    CHECK_INT(kt_edit_dirty_count(e), 1);
    CHECK_STR(kt_edit_status(e), "1 unsaved change");
    /* tick it again: the stored primary is primary again, and the row is clean */
    CHECK_INT(kt_edit_set_role(e, 0, opus, 1), 0);
    CHECK_STR(kt_edit_roles_text(e, 0), "OPUS, CODER, EYES");
    CHECK(!kt_edit_row_dirty(e, 0));
    CHECK_STR(kt_edit_status(e), "");

    /* the last role cannot go */
    CHECK_INT(kt_edit_set_role(e, 1, haiku, 0), -1);
    CHECK(kt_edit_has_role(e, 1, haiku));
    CHECK(strstr(kt_edit_status(e), "at least one role") != NULL);
    CHECK_INT(kt_edit_dirty_count(e), 0);
    /* swap: tick another first, then untick the old one */
    CHECK_INT(kt_edit_set_role(e, 1, eyes, 1), 0);
    CHECK_STR(kt_edit_roles_text(e, 1), "HAIKU, EYES");
    CHECK_INT(kt_edit_set_role(e, 1, haiku, 0), 0);
    CHECK_STR(kt_edit_roles_text(e, 1), "EYES");
    CHECK_INT(kt_edit_set_role(e, 1, eyes, 0), -1);

    /* a role that is only ticked (not stored) comes after the stored ones, in class order */
    CHECK_INT(kt_edit_set_role(e, 0, coder, 0), 0);
    CHECK_STR(kt_edit_roles_text(e, 0), "OPUS, EYES");

    /* out-of-range arguments are ignored */
    CHECK_INT(kt_edit_set_role(e, 99, 0, 1), -1);
    CHECK_INT(kt_edit_set_role(e, 0, 99, 1), -1);
    kt_edit_set_enabled(e, 99, 1);

    kt_edit_cancel(e);
    CHECK_INT(kt_edit_dirty_count(e), 0);
    CHECK_STR(kt_edit_roles_text(e, 0), "OPUS, CODER, EYES");
    CHECK_STR(kt_edit_roles_text(e, 1), "HAIKU");
    CHECK_STR(kt_edit_status(e), "Changes discarded");
    kt_edit_free(e);
}

static void test_plan_and_finish(void)
{
    kt_edit *e = loaded();
    int n = -1, changed, i;
    kt_edit_call *calls;

    calls = kt_edit_plan(e, &n);                       /* nothing dirty */
    CHECK(calls == NULL);
    CHECK_INT(n, 0);
    CHECK_STR(kt_edit_status(e), "No changes");
    CHECK_INT(kt_edit_busy(e), 0);

    kt_edit_set_enabled(e, 1, 1);                              /* haiku on */
    kt_edit_set_role(e, 0, cls(e, "OPUS"), 0);                /* opus: CODER, EYES */
    kt_edit_set_enabled(e, 0, 0);                              /* opus off */
    CHECK_INT(kt_edit_dirty_count(e), 2);
    calls = kt_edit_plan(e, &n);
    CHECK(calls != NULL);
    CHECK_INT(n, 3);
    CHECK_INT(kt_edit_busy(e), 1);
    /* roles first, then the enables */
    CHECK_STR(calls[0].path, "/kiko/v1/models/opus/roles");
    CHECK_STR(calls[0].body, "{\"roles\":[\"CODER\",\"EYES\"],\"primary\":\"CODER\"}");
    CHECK_INT(calls[0].is_roles, 1);
    CHECK_STR(calls[1].path, "/kiko/v1/models/opus/enabled");
    CHECK_STR(calls[1].body, "{\"enabled\":false}");
    CHECK_STR(calls[2].path, "/kiko/v1/models/haiku/enabled");
    CHECK_STR(calls[2].body, "{\"enabled\":true}");

    /* busy: edits and a second plan are refused */
    kt_edit_set_enabled(e, 2, 0);
    CHECK_INT(kt_edit_enabled(e, 2), 1);
    CHECK_INT(kt_edit_set_role(e, 2, cls(e, "OPUS"), 1), -1);
    CHECK(kt_edit_plan(e, &i) == NULL);
    {
        kt_json *m = J(MODELS), *c = J(CLASSES);
        CHECK_INT(kt_edit_load(e, kt_json_get(m, "models"), kt_json_get(c, "classes")), -1);   /* no reload while saving */
        kt_json_free(m);
        kt_json_free(c);
    }

    /* partial failure: the roles and opus-off were written, haiku did not answer its ping */
    calls[0].ok = calls[1].ok = 1;
    calls[2].ok = 0;
    snprintf(calls[2].err, sizeof calls[2].err, "haiku did not answer, left disabled");
    changed = kt_edit_finish(e, calls, n);
    CHECK_INT(changed, 1);                              /* opus changed; haiku put back */
    CHECK_INT(kt_edit_busy(e), 0);
    CHECK_INT(kt_edit_enabled(e, 0), 0);
    CHECK_INT(kt_edit_enabled(e, 1), 0);                /* put back */
    CHECK_STR(kt_edit_roles_text(e, 0), "CODER, EYES");
    CHECK_INT(kt_edit_dirty_count(e), 0);
    CHECK_STR(kt_edit_status(e), "1 model changed. Failed: haiku enabled: haiku did not answer, left disabled");
    free(calls);

    /* the stored state moved on: a further cancel keeps the saved roles */
    kt_edit_set_role(e, 0, cls(e, "SONNET"), 1);
    kt_edit_cancel(e);
    CHECK_STR(kt_edit_roles_text(e, 0), "CODER, EYES");

    /* everything fails: the stored state is untouched */
    kt_edit_set_role(e, 0, cls(e, "OPUS"), 1);
    calls = kt_edit_plan(e, &n);
    CHECK_INT(n, 1);
    snprintf(calls[0].err, sizeof calls[0].err, "kiko is not running");
    CHECK_INT(kt_edit_finish(e, calls, n), 0);
    CHECK_STR(kt_edit_roles_text(e, 0), "CODER, EYES");
    CHECK_STR(kt_edit_status(e), "0 models changed. Failed: opus roles: kiko is not running");
    free(calls);
    kt_edit_free(e);
}

static void test_reload_keeps_edits(void)
{
    kt_edit *e = loaded();
    kt_json *m, *c;
    /* edit opus (roles) and haiku (enabled); the server meanwhile disables qwen, renames nothing */
    kt_edit_set_role(e, 0, cls(e, "EYES"), 0);
    kt_edit_set_enabled(e, 1, 1);
    m = J("{\"models\":["
          "{\"name\":\"opus\",\"class\":\"OPUS\",\"roles\":[\"OPUS\",\"CODER\",\"EYES\"],\"enabled\":true,\"status\":\"down\"},"
          "{\"name\":\"haiku\",\"class\":\"HAIKU\",\"roles\":[\"HAIKU\"],\"enabled\":false,\"status\":\"ok\"},"
          "{\"name\":\"qwen\",\"class\":\"SONNET\",\"roles\":[\"SONNET\"],\"enabled\":false,\"status\":\"ok\"},"
          "{\"name\":\"new\",\"class\":\"EYES\",\"roles\":[\"EYES\"],\"enabled\":true}]}");
    c = J(CLASSES);
    CHECK_INT(kt_edit_load(e, kt_json_get(m, "models"), kt_json_get(c, "classes")), 0);
    kt_json_free(m);
    kt_json_free(c);
    CHECK_INT(kt_edit_nmodels(e), 4);
    CHECK_STR(kt_edit_roles_text(e, 0), "OPUS, CODER");          /* unsaved edit survived */
    CHECK_STR(kt_edit_model_status(e, 0), "down");                /* the display columns are fresh */
    CHECK_STR(kt_edit_model_status(e, 1), "not checked");         /* "ok" but never pinged */
    CHECK_INT(kt_edit_enabled(e, 1), 1);                          /* unsaved enable survived */
    CHECK_INT(kt_edit_enabled(e, 2), 0);                          /* untouched row follows the server */
    CHECK_STR(kt_edit_roles_text(e, 2), "SONNET");
    CHECK_STR(kt_edit_model_name(e, 3), "new");
    CHECK_INT(kt_edit_dirty_count(e), 2);
    kt_edit_cancel(e);
    CHECK_STR(kt_edit_roles_text(e, 0), "OPUS, CODER, EYES");     /* cancel goes back to the NEW stored values */
    CHECK_INT(kt_edit_enabled(e, 1), 0);
    kt_edit_free(e);
}

static void test_safety(void)
{
    kt_edit *e = kt_edit_new();
    kt_json *m = J("{\"models\":[{\"name\":\"a\\\"b\",\"class\":\"X\"},{\"name\":\"..\",\"class\":\"X\"},"
                   "{\"name\":\"ok-1.2:x\",\"class\":\"OPUS\\\"}\",\"roles\":[\"OPUS\",\"A\\\"B\"]}]}");
    CHECK(m != NULL);
    CHECK_INT(kt_edit_load(e, kt_json_get(m, "models"), NULL), 0);
    CHECK_INT(kt_edit_nmodels(e), 1);
    CHECK_STR(kt_edit_roles_text(e, 0), "OPUS");                  /* the injected class names are ignored */
    kt_json_free(m);
    CHECK_INT(kt_edit_load(e, NULL, NULL), -1);
    kt_edit_free(e);
    CHECK_STR(kt_edit_roles_text(NULL, 0), "");
    CHECK_INT(kt_edit_nmodels(NULL), 0);
}

/* A reload keeps only the PART the user edited: the other part follows the server (a save must not write back a
 * stale value another client has changed meanwhile). */
static void test_reload_keeps_only_edited_part(void)
{
    kt_edit *e = loaded();
    kt_json *m, *c;
    int n = 0;
    kt_edit_call *calls;
    kt_edit_set_enabled(e, 1, 1);                         /* haiku: only enabled edited */
    kt_edit_set_role(e, 0, cls(e, "EYES"), 0);            /* opus: only roles edited */
    m = J("{\"models\":["
          "{\"name\":\"opus\",\"class\":\"OPUS\",\"roles\":[\"OPUS\",\"CODER\",\"EYES\"],\"enabled\":false},"
          "{\"name\":\"haiku\",\"class\":\"HAIKU\",\"roles\":[\"HAIKU\",\"CODER\"],\"enabled\":false}]}");
    c = J(CLASSES);
    CHECK_INT(kt_edit_load(e, kt_json_get(m, "models"), kt_json_get(c, "classes")), 0);
    kt_json_free(m);
    kt_json_free(c);
    CHECK_STR(kt_edit_roles_text(e, 0), "OPUS, CODER");   /* the roles edit survived */
    CHECK_INT(kt_edit_enabled(e, 0), 0);                  /* the server's disable is taken (not edited here) */
    CHECK_STR(kt_edit_roles_text(e, 1), "HAIKU, CODER");  /* the server's new roles are taken (not edited here) */
    CHECK_INT(kt_edit_enabled(e, 1), 1);                  /* the enable edit survived */
    calls = kt_edit_plan(e, &n);
    CHECK(calls != NULL);
    CHECK_INT(n, 2);
    if (calls && n == 2) {
        CHECK_STR(calls[0].path, "/kiko/v1/models/opus/roles");
        CHECK_STR(calls[1].path, "/kiko/v1/models/haiku/enabled");
    }
    free(calls);
    kt_edit_free(e);
}

/* A model name or a role list too long for the call buffers is never sent truncated: the call fails up front. */
static void test_oversize_calls_prefailed(void)
{
    kt_edit *e = kt_edit_new();
    kt_sb sb;
    char *js, longname[201];
    kt_json *m;
    int i, n = 0;
    kt_edit_call *calls;
    memset(longname, 'm', 200);
    longname[200] = '\0';
    kt_sb_init(&sb);
    kt_sb_printf(&sb, "{\"models\":[{\"name\":\"%s\",\"class\":\"OPUS\",\"roles\":[\"OPUS\"],\"enabled\":false},"
                      "{\"name\":\"wide\",\"class\":\"OPUS\",\"roles\":[\"OPUS\"", longname);
    for (i = 0; i < 60; i++) kt_sb_printf(&sb, ",\"CLASS_WITH_A_RATHER_LONG_NAME_%02d\"", i);
    kt_sb_append(&sb, "],\"enabled\":true}]}");
    js = kt_sb_take(&sb);
    m = J(js);
    free(js);
    CHECK(m != NULL);
    CHECK_INT(kt_edit_load(e, kt_json_get(m, "models"), NULL), 0);
    kt_json_free(m);
    CHECK_INT(kt_edit_nmodels(e), 2);
    kt_edit_set_enabled(e, 0, 1);                                   /* the long name: enable */
    CHECK_INT(kt_edit_set_role(e, 1, 0, 0), 0);                     /* wide: untick OPUS, 60 long roles left */
    calls = kt_edit_plan(e, &n);
    CHECK(calls != NULL);
    CHECK_INT(n, 2);
    if (calls && n == 2) {
        CHECK_INT(calls[0].is_roles, 1);
        CHECK(calls[0].err[0] != '\0');                             /* the body would not fit: failed up front */
        CHECK_INT(calls[1].is_roles, 0);
        CHECK(calls[1].err[0] != '\0');                             /* the name would not fit: failed up front */
        CHECK_INT(kt_edit_finish(e, calls, n), 0);
        CHECK_INT(kt_edit_enabled(e, 0), 0);                        /* put back */
        CHECK_INT(kt_edit_dirty_count(e), 0);
        CHECK(strstr(kt_edit_status(e), "too long") != NULL);
    }
    free(calls);
    kt_edit_free(e);
}

static const char *KP_MODELS =
    "{\"models\":["
    "{\"name\":\"opus\",\"class\":\"OPUS\",\"roles\":[\"OPUS\"],\"enabled\":true,\"status\":\"ok\","
    "\"key_ref\":\"keystore:ANTHROPIC_API_KEY\",\"key_present\":true,\"key_hint\":\"wxyz\","
    "\"last_ping_at\":\"2026-11-28T08:00:00.123456+00:00\",\"last_ping_ok\":true,\"last_ping_ms\":340,"
    "\"last_ping_error\":null},"
    "{\"name\":\"gem\",\"class\":\"SONNET\",\"roles\":[\"SONNET\"],\"enabled\":false,\"status\":\"unknown\","
    "\"key_ref\":\"GEMINI_API_KEY\",\"key_present\":false,\"key_hint\":null,"
    "\"last_ping_at\":\"2026-11-28T09:00:00+00:00\",\"last_ping_ok\":false,\"last_ping_ms\":40000,"
    "\"last_ping_error\":\"timeout after 40 s\"},"
    "{\"name\":\"local\",\"class\":\"HAIKU\",\"roles\":[\"HAIKU\"],\"enabled\":false,\"status\":\"unknown\","
    "\"key_ref\":null,\"key_present\":false,\"key_hint\":null,"
    "\"last_ping_at\":null,\"last_ping_ok\":null,\"last_ping_ms\":null,\"last_ping_error\":null}"
    "]}";

static void test_iso_and_clock(void)
{
    long long t = 0;
    char buf[40];
    CHECK_INT(kt_edit_parse_iso("2026-11-28T08:00:00Z", &t), 0);
    CHECK(t == 1795852800LL);
    CHECK_INT(kt_edit_parse_iso("2026-11-28T10:00:00.5+02:00", &t), 0);    /* fraction and offset */
    CHECK(t == 1795852800LL);
    CHECK_INT(kt_edit_parse_iso("2026-11-28 03:30:00-04:30", &t), 0);
    CHECK(t == 1795852800LL);
    CHECK_INT(kt_edit_parse_iso("2000-02-29T23:59:59+00:00", &t), 0);      /* leap day */
    CHECK(t == 951868799LL);
    CHECK_INT(kt_edit_parse_iso("2026-13-01T00:00:00Z", &t), -1);
    CHECK_INT(kt_edit_parse_iso("yesterday", &t), -1);
    CHECK_INT(kt_edit_parse_iso("2026-11-28T08:00:00+0x", &t), -1);
    CHECK_INT(kt_edit_parse_iso(NULL, &t), -1);

    kt_edit_fmt_clock(NULL, 0, buf, sizeof buf);
    CHECK_STR(buf, "never");
    kt_edit_fmt_clock("", 0, buf, sizeof buf);
    CHECK_STR(buf, "never");
    kt_edit_fmt_clock("junk", 0, buf, sizeof buf);
    CHECK_STR(buf, "?");
    kt_edit_fmt_clock("2026-11-28T08:00:00Z", 1795852800LL, buf, sizeof buf);   /* same day: HH:MM (local time) */
    CHECK(strlen(buf) == 5 && buf[2] == ':');
    kt_edit_fmt_clock("2026-11-28T08:00:00Z", 1795852800LL + 3 * 86400LL, buf, sizeof buf);   /* other day: date too */
    CHECK(strlen(buf) == 16 && buf[4] == '-' && buf[10] == ' ' && buf[13] == ':');
}

static void test_key_and_ping_columns(void)
{
    kt_edit *e = kt_edit_new();
    kt_json *m = J(KP_MODELS), *rep;
    char buf[200];
    CHECK_INT(kt_edit_load(e, kt_json_get(m, "models"), NULL), 0);
    kt_json_free(m);
    CHECK_INT(kt_edit_nmodels(e), 3);
    CHECK_INT(kt_edit_find(e, "gem"), 1);
    CHECK_INT(kt_edit_find(e, "nope"), -1);

    /* key column: the reference (never a value), its state, "no key set" */
    CHECK_STR(kt_edit_key_text(e, 0), "keystore:ANTHROPIC_API_KEY");
    CHECK_INT(kt_edit_key_state(e, 0), KT_KEY_PRESENT);
    CHECK_STR(kt_edit_key_hint(e, 0), "wxyz");
    CHECK_STR(kt_edit_key_text(e, 1), "GEMINI_API_KEY");
    CHECK_INT(kt_edit_key_state(e, 1), KT_KEY_MISSING);
    CHECK_STR(kt_edit_key_hint(e, 1), "");
    CHECK_STR(kt_edit_key_text(e, 2), "no key set");
    CHECK_STR(kt_edit_key_ref(e, 2), "");
    CHECK_INT(kt_edit_key_state(e, 2), KT_KEY_NONE);

    /* last check and the status reason */
    kt_edit_last_check(e, 0, buf, sizeof buf);
    CHECK(strchr(buf, ':') != NULL && strstr(buf, "failed") == NULL);
    kt_edit_last_check(e, 1, buf, sizeof buf);
    CHECK(strstr(buf, " failed") != NULL);
    kt_edit_last_check(e, 2, buf, sizeof buf);
    CHECK_STR(buf, "never");
    kt_edit_status_reason(e, 0, buf, sizeof buf);
    CHECK(strncmp(buf, "last check ", 11) == 0 && strstr(buf, " ok, 340 ms") != NULL);
    kt_edit_status_reason(e, 1, buf, sizeof buf);
    CHECK(strstr(buf, "failed: timeout after 40 s") != NULL);
    kt_edit_status_reason(e, 2, buf, sizeof buf);
    CHECK_STR(buf, "not checked yet - press Ping");
    CHECK_STR(kt_edit_model_status(e, 0), "ok");
    CHECK_STR(kt_edit_model_status(e, 1), "ping failed");            /* last ping failed, status only unknown */
    CHECK_STR(kt_edit_model_status(e, 2), "not checked");            /* never pinged */

    /* a ping: pinging..., refused twice, the answer updates the row at once */
    CHECK_INT(kt_edit_set_pinging(e, 2), 0);
    CHECK_INT(kt_edit_set_pinging(e, 2), -1);
    CHECK_INT(kt_edit_pinging(e, 2), 1);
    CHECK_STR(kt_edit_status(e), "local: pinging... (up to 40 s)");
    kt_edit_last_check(e, 2, buf, sizeof buf);
    CHECK_STR(buf, "pinging...");
    kt_edit_status_reason(e, 2, buf, sizeof buf);
    CHECK(strncmp(buf, "pinging...", 10) == 0);
    m = J(KP_MODELS);                                    /* a reload while pinging keeps the flag */
    CHECK_INT(kt_edit_load(e, kt_json_get(m, "models"), NULL), 0);
    kt_json_free(m);
    CHECK_INT(kt_edit_pinging(e, 2), 1);
    rep = J("{\"name\":\"local\",\"ok\":true,\"ms\":12,\"error\":null,\"at\":\"2026-11-28T08:00:00+00:00\"}");
    kt_edit_ping_done(e, "local", rep, 200, "", "");
    kt_json_free(rep);
    CHECK_INT(kt_edit_pinging(e, 2), 0);
    CHECK_STR(kt_edit_status(e), "local: ping ok, 12 ms");
    CHECK_STR(kt_edit_model_status(e, 2), "ok");                     /* was "unknown" on the server: now ok */
    kt_edit_status_reason(e, 2, buf, sizeof buf);
    CHECK(strstr(buf, " ok, 12 ms") != NULL);

    /* a failed ping, the cap refusal, a network error, a row that vanished */
    kt_edit_set_pinging(e, 0);
    rep = J("{\"name\":\"opus\",\"ok\":false,\"ms\":40001,\"error\":\"HTTP 401 from upstream\",\"at\":\"2026-11-28T08:00:00Z\"}");
    kt_edit_ping_done(e, "opus", rep, 200, "", "");
    kt_json_free(rep);
    CHECK_STR(kt_edit_status(e), "opus: ping failed - HTTP 401 from upstream");
    CHECK_STR(kt_edit_model_status(e, 0), "ping failed");            /* server status stays ok */
    kt_edit_status_reason(e, 0, buf, sizeof buf);
    CHECK(strstr(buf, "failed: HTTP 401 from upstream") != NULL);
    kt_edit_set_pinging(e, 1);
    kt_edit_ping_done(e, "gem", NULL, 409, "cap_reached", "gem is a paid model and the monthly cap is reached");
    CHECK_STR(kt_edit_status(e), "gem: not pinged - the monthly cap is reached (nothing was sent)");
    CHECK_INT(kt_edit_pinging(e, 1), 0);
    kt_edit_status_reason(e, 1, buf, sizeof buf);                   /* the stored ping stays */
    CHECK(strstr(buf, "timeout after 40 s") != NULL);
    kt_edit_ping_done(e, "gem", NULL, 0, "", "kiko is not running");
    CHECK_STR(kt_edit_status(e), "gem: ping error - kiko is not running");
    kt_edit_ping_done(e, "gone", NULL, 404, "not_found", "unknown model gone");
    CHECK_STR(kt_edit_status(e), "gone: ping error - unknown model gone");
    kt_edit_free(e);
}

static void test_check_key_ref(void)
{
    char norm[96], err[160];
    CHECK_INT(kt_edit_check_key_ref("  keystore:ANTHROPIC_API_KEY ", norm, sizeof norm, err, sizeof err), 0);
    CHECK_STR(norm, "keystore:ANTHROPIC_API_KEY");
    CHECK_INT(kt_edit_check_key_ref("OPENAI_API_KEY", norm, sizeof norm, err, sizeof err), 0);
    CHECK_STR(norm, "OPENAI_API_KEY");
    CHECK_INT(kt_edit_check_key_ref("env:_X1", norm, sizeof norm, err, sizeof err), 0);
    CHECK_INT(kt_edit_check_key_ref("dotenv:A", norm, sizeof norm, err, sizeof err), 0);
    CHECK_INT(kt_edit_check_key_ref("", norm, sizeof norm, err, sizeof err), -1);
    CHECK(strstr(err, "NAME") != NULL);
    CHECK_INT(kt_edit_check_key_ref("vault:X", norm, sizeof norm, err, sizeof err), -1);
    CHECK(strstr(err, "source") != NULL);
    CHECK_INT(kt_edit_check_key_ref("/personal/X_API_KEY", norm, sizeof norm, err, sizeof err), -1);
    CHECK_INT(kt_edit_check_key_ref("1ABC", norm, sizeof norm, err, sizeof err), -1);
    CHECK_INT(kt_edit_check_key_ref("env:", norm, sizeof norm, err, sizeof err), -1);
    /* a pasted key value is refused and never echoed */
    CHECK_INT(kt_edit_check_key_ref("sk-ant-api03-SECRETVALUE", norm, sizeof norm, err, sizeof err), -1);
    CHECK(strstr(err, "SECRET") == NULL);
    CHECK_STR(norm, "");
    CHECK_INT(kt_edit_check_key_ref("A234567890123456789012345678901234567890123456789012345678901234", norm, sizeof norm,
                                    err, sizeof err), 0);                                  /* 64: the limit */
    CHECK_INT(kt_edit_check_key_ref("A2345678901234567890123456789012345678901234567890123456789012345", norm,
                                    sizeof norm, err, sizeof err), -1);                    /* 65 */
}

int main(void)
{
    test_load();
    test_roles_rules();
    test_plan_and_finish();
    test_reload_keeps_edits();
    test_reload_keeps_only_edited_part();
    test_oversize_calls_prefailed();
    test_safety();
    test_iso_and_clock();
    test_key_and_ping_columns();
    test_check_key_ref();
    KT_TEST_DONE();
}
