/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-opus-5-5
 * Tests of the shared "Export / Import" logic (kt_exchange.c): formats, file names, import query, the import report
 * and the doctor report as text (same texts as tray/tk/exchange.py).
 */
#include <stdlib.h>
#include <string.h>

#include "kt_exchange.h"
#include "kt_json.h"
#include "kt_test.h"

static kt_json *J(const char *s) { return kt_json_parse(s, strlen(s)); }

static void test_formats(void)
{
    char path[160];
    CHECK_STR(kt_exchange_format_id(0), "xml");
    CHECK_STR(kt_exchange_format_label(2), "LiteLLM config.yaml");
    CHECK_STR(kt_exchange_default_name(1), "kiko-models.yaml");
    CHECK_STR(kt_exchange_format_id(3), "");
    CHECK_INT(kt_exchange_format_index("litellm"), 2);
    CHECK_INT(kt_exchange_format_index("json"), -1);
    CHECK_INT(kt_exchange_guess_format("C:\\Users\\x\\kiko-models.XML"), 0);
    CHECK_INT(kt_exchange_guess_format("/tmp/models.yml"), 1);
    CHECK_INT(kt_exchange_guess_format("D:\\litellm\\config.yaml"), 2);
    CHECK_INT(kt_exchange_guess_format("notes.txt"), -1);
    CHECK_INT(kt_exchange_import_path(path, sizeof path, "yaml", 1, 1, 0), 0);
    CHECK_STR(path, "/kiko/v1/import?format=yaml&dry_run=1&allow_retarget=1");
    CHECK_INT(kt_exchange_import_path(path, sizeof path, "xml", 0, 0, 1), 0);
    CHECK_STR(path, "/kiko/v1/import?format=xml&dry_run=0&prune=1");
    CHECK_INT(kt_exchange_import_path(path, sizeof path, "../x", 1, 0, 0), -1);
    CHECK_STR(path, "");
}

static void test_diff(void)
{
    kt_json *rep = J("{\"format\":\"yaml\",\"dry_run\":true,\"applied\":false,\"backup\":null,"
                     "\"added\":[{\"name\":\"n\",\"model\":\"openai/gpt-x\",\"roles\":[\"HAIKU\",\"EYES\"]}],"
                     "\"changed\":[{\"name\":\"opus\",\"fields\":[\"price\",\"timeout\"]}],"
                     "\"unchanged\":[\"haiku\"],\"removed\":[\"old\"],\"losses\":[\"toolshim\"],\"errors\":[]}");
    char *t = kt_exchange_render_diff(rep);
    CHECK(t != NULL);
    if (t) {
        CHECK(strstr(t, "Preview: 1 added, 1 changed, 1 unchanged, 1 not in the file\n") == t);
        CHECK(strstr(t, "+ n  ->  openai/gpt-x  [HAIKU, EYES]  (added disabled)\n") != NULL);
        CHECK(strstr(t, "~ opus  changes: price, timeout\n") != NULL);
        CHECK(strstr(t, "= haiku\n") != NULL);
        CHECK(strstr(t, "- old  (deleted only with the delete option)\n") != NULL);
        CHECK(strstr(t, "! lost in this format: toolshim\n") != NULL);
    }
    free(t);
    CHECK_INT(kt_exchange_can_apply(rep, 0), 1);
    kt_json_free(rep);

    /* only removals: Apply only with prune */
    rep = J("{\"added\":[],\"changed\":[],\"unchanged\":[\"a\"],\"removed\":[\"old\"],\"errors\":[]}");
    CHECK_INT(kt_exchange_can_apply(rep, 0), 0);
    CHECK_INT(kt_exchange_can_apply(rep, 1), 1);
    kt_json_free(rep);

    /* a refusal: errors first, nothing written, no Apply */
    rep = J("{\"applied\":false,\"added\":[],\"changed\":[],\"unchanged\":[],\"removed\":[],"
            "\"errors\":[\"line 3: bad class\"]}");
    t = kt_exchange_render_diff(rep);
    CHECK(t && strstr(t, "ERROR: line 3: bad class\nNothing was written.\nPreview: 0 added") == t);
    free(t);
    CHECK_INT(kt_exchange_can_apply(rep, 1), 0);
    CHECK_INT(kt_exchange_can_apply(NULL, 1), 0);
    kt_json_free(rep);

    /* applied: deleted, backup */
    rep = J("{\"applied\":true,\"backup\":\"kiko.db.bak-1\",\"added\":[],\"changed\":[],\"unchanged\":[],"
            "\"removed\":[\"old\"],\"errors\":[]}");
    t = kt_exchange_render_diff(rep);
    CHECK(t && strstr(t, "Applied: 0 added, 0 changed, 0 unchanged, 1 deleted\n") == t);
    CHECK(t && strstr(t, "- old  (deleted)\n") != NULL);
    CHECK(t && strstr(t, "Backup of the database: kiko.db.bak-1\n") != NULL);
    free(t);
    kt_json_free(rep);
}

static void test_doctor(void)
{
    kt_json *rep = J("{\"summary\":{\"models\":4,\"enabled\":2,\"keys_missing\":1,\"errors\":1,\"warnings\":1},"
                     "\"live_ping\":false,\"problems\":["
                     "{\"severity\":\"warning\",\"model\":\"gem\",\"code\":\"stale_ping\",\"message\":\"not pinged for 30 days\"},"
                     "{\"severity\":\"error\",\"model\":\"opus\",\"code\":\"key_missing\",\"message\":\"no key under ANTHROPIC_API_KEY\"},"
                     "{\"severity\":\"info\",\"code\":\"note\"}]}");
    char *t = kt_exchange_render_doctor(rep);
    CHECK(t != NULL);
    if (t) {
        const char *e = strstr(t, "ERROR (1)\n"), *w = strstr(t, "WARNING (1)\n"), *i = strstr(t, "INFO (1)\n");
        CHECK(strstr(t, "4 models, 2 enabled, 1 keys missing, 1 errors, 1 warnings\n") == t);
        CHECK(e && w && i && e < w && w < i);                    /* grouped by severity, errors first */
        CHECK(strstr(t, "   opus: no key under ANTHROPIC_API_KEY  [key_missing]\n") != NULL);
        CHECK(strstr(t, "   -: note  [note]\n") != NULL);          /* no model, no message: the code */
    }
    free(t);
    kt_json_free(rep);
    rep = J("{\"summary\":{\"models\":1,\"enabled\":1},\"live_ping\":true,\"problems\":[]}");
    t = kt_exchange_render_doctor(rep);
    CHECK(t && strstr(t, "(live ping done)\nNo problems found.\n") != NULL);
    free(t);
    kt_json_free(rep);
}

int main(void)
{
    test_formats();
    test_diff();
    test_doctor();
    KT_TEST_DONE();
}
