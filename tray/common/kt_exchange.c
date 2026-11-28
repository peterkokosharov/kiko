/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-opus-5-5
 */
#include "kt_exchange.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "kt_json.h"
#include "kt_util.h"

static const char *const ids[KT_EX_NFORMATS] = { "xml", "yaml", "litellm" };
static const char *const labels[KT_EX_NFORMATS] = { "kiko XML", "kiko YAML", "LiteLLM config.yaml" };
static const char *const names[KT_EX_NFORMATS] = { "kiko-models.xml", "kiko-models.yaml", "config.yaml" };

const char *kt_exchange_format_id(int i) { return (i >= 0 && i < KT_EX_NFORMATS) ? ids[i] : ""; }
const char *kt_exchange_format_label(int i) { return (i >= 0 && i < KT_EX_NFORMATS) ? labels[i] : ""; }
const char *kt_exchange_default_name(int i) { return (i >= 0 && i < KT_EX_NFORMATS) ? names[i] : ""; }

int kt_exchange_format_index(const char *id)
{
    int i;
    for (i = 0; id && i < KT_EX_NFORMATS; i++)
        if (strcmp(ids[i], id) == 0) return i;
    return -1;
}

static int ends_with_ci(const char *s, const char *suffix)
{
    size_t a = strlen(s), b = strlen(suffix);
    return a >= b && kt_strncasecmp(s + a - b, suffix, b) == 0;
}

int kt_exchange_guess_format(const char *filename)
{
    const char *base, *p;
    if (!filename) return -1;
    base = filename;
    for (p = filename; *p; p++)
        if (*p == '/' || *p == '\\') base = p + 1;
    if (ends_with_ci(base, ".xml")) return 0;
    if (ends_with_ci(base, ".yaml") || ends_with_ci(base, ".yml"))
        return kt_strncasecmp(base, "config", 6) == 0 ? 2 : 1;
    return -1;
}

int kt_exchange_import_path(char *buf, size_t sz, const char *fmt, int dry_run, int retarget, int prune)
{
    if (!buf || sz == 0) return -1;
    buf[0] = '\0';
    if (kt_exchange_format_index(fmt) < 0) return -1;
    if (snprintf(buf, sz, "/kiko/v1/import?format=%s&dry_run=%d%s%s", fmt, dry_run ? 1 : 0,
                 retarget ? "&allow_retarget=1" : "", prune ? "&prune=1" : "") >= (int)sz) {
        buf[0] = '\0';
        return -1;
    }
    return 0;
}

/* an item of "added"/"changed"/... is an object with "name" or a plain string */
static const char *item_name(const kt_json *it)
{
    const char *s = kt_json_string(it, NULL);
    if (s) return s;
    return kt_json_string(kt_json_get(it, "name"), "?");
}

static void join_strings(kt_sb *sb, const kt_json *arr)
{
    size_t i, n = kt_json_count(arr);
    for (i = 0; i < n; i++) {
        const kt_json *v = kt_json_at(arr, i);
        const char *s = kt_json_string(v, NULL);
        char num[32];
        if (!s && kt_json_is_number(v)) { snprintf(num, sizeof num, "%g", kt_json_number(v, 0.0)); s = num; }
        kt_sb_printf(sb, "%s%s", i ? ", " : "", s ? s : "?");
    }
}

char *kt_exchange_render_diff(const struct cJSON *rep)
{
    kt_sb sb;
    const kt_json *errors = kt_json_get(rep, "errors"), *added = kt_json_get(rep, "added");
    const kt_json *changed = kt_json_get(rep, "changed"), *same = kt_json_get(rep, "unchanged");
    const kt_json *removed = kt_json_get(rep, "removed"), *losses = kt_json_get(rep, "losses");
    int applied = kt_json_bool(kt_json_get(rep, "applied"), 0);
    size_t i, nerr = kt_json_count(errors);

    kt_sb_init(&sb);
    for (i = 0; i < nerr; i++) kt_sb_printf(&sb, "ERROR: %s\n", kt_json_string(kt_json_at(errors, i), "?"));
    if (nerr) kt_sb_append(&sb, "Nothing was written.\n");
    kt_sb_printf(&sb, "%s: %lu added, %lu changed, %lu unchanged, %lu %s\n", applied ? "Applied" : "Preview",
                 (unsigned long)kt_json_count(added), (unsigned long)kt_json_count(changed),
                 (unsigned long)kt_json_count(same), (unsigned long)kt_json_count(removed),
                 applied ? "deleted" : "not in the file");
    for (i = 0; i < kt_json_count(added); i++) {
        const kt_json *a = kt_json_at(added, i);
        const kt_json *roles = kt_json_get(a, "roles");
        kt_sb_printf(&sb, "+ %s  ->  %s", item_name(a), kt_json_string(kt_json_get(a, "model"), ""));
        if (kt_json_count(roles)) { kt_sb_append(&sb, "  ["); join_strings(&sb, roles); kt_sb_append(&sb, "]"); }
        kt_sb_append(&sb, "  (added disabled)\n");
    }
    for (i = 0; i < kt_json_count(changed); i++) {
        const kt_json *c = kt_json_at(changed, i);
        const kt_json *f = kt_json_get(c, "fields");
        kt_sb_printf(&sb, "~ %s  changes: ", item_name(c));
        if (kt_json_count(f)) join_strings(&sb, f); else kt_sb_append(&sb, "?");
        kt_sb_append(&sb, "\n");
    }
    for (i = 0; i < kt_json_count(same); i++) kt_sb_printf(&sb, "= %s\n", item_name(kt_json_at(same, i)));
    for (i = 0; i < kt_json_count(removed); i++)
        kt_sb_printf(&sb, "- %s  (%s)\n", item_name(kt_json_at(removed, i)),
                     applied ? "deleted" : "deleted only with the delete option");
    for (i = 0; i < kt_json_count(losses); i++)
        kt_sb_printf(&sb, "! lost in this format: %s\n", kt_json_string(kt_json_at(losses, i), "?"));
    if (applied && kt_json_string(kt_json_get(rep, "backup"), NULL))
        kt_sb_printf(&sb, "Backup of the database: %s\n", kt_json_string(kt_json_get(rep, "backup"), ""));
    return kt_sb_take(&sb);
}

int kt_exchange_can_apply(const struct cJSON *rep, int prune)
{
    if (!rep || kt_json_count(kt_json_get(rep, "errors")) > 0) return 0;
    return kt_json_count(kt_json_get(rep, "added")) > 0 || kt_json_count(kt_json_get(rep, "changed")) > 0
           || (prune && kt_json_count(kt_json_get(rep, "removed")) > 0);
}

static void num_or_q(char *buf, size_t sz, const kt_json *v)
{
    if (kt_json_is_number(v)) snprintf(buf, sz, "%.0f", kt_json_number(v, 0.0));
    else snprintf(buf, sz, "?");
}

char *kt_exchange_render_doctor(const struct cJSON *rep)
{
    static const char *const sev[] = { "error", "warning", "info" };
    static const char *const SEV[] = { "ERROR", "WARNING", "INFO" };
    kt_sb sb;
    const kt_json *s = kt_json_get(rep, "summary"), *probs = kt_json_get(rep, "problems");
    char models[24], enabled[24];
    size_t i, n = kt_json_count(probs), shown = 0;
    int k;

    kt_sb_init(&sb);
    num_or_q(models, sizeof models, kt_json_get(s, "models"));
    num_or_q(enabled, sizeof enabled, kt_json_get(s, "enabled"));
    kt_sb_printf(&sb, "%s models, %s enabled, %.0f keys missing, %.0f errors, %.0f warnings%s\n", models, enabled,
                 kt_json_number(kt_json_get(s, "keys_missing"), 0.0), kt_json_number(kt_json_get(s, "errors"), 0.0),
                 kt_json_number(kt_json_get(s, "warnings"), 0.0),
                 kt_json_bool(kt_json_get(rep, "live_ping"), 0) ? "  (live ping done)" : "");
    for (k = 0; k < 3; k++) {
        size_t cnt = 0;
        for (i = 0; i < n; i++)
            if (strcmp(kt_json_string(kt_json_get(kt_json_at(probs, i), "severity"), "info"), sev[k]) == 0) cnt++;
        if (!cnt) continue;
        kt_sb_printf(&sb, "%s (%lu)\n", SEV[k], (unsigned long)cnt);
        for (i = 0; i < n; i++) {
            const kt_json *p = kt_json_at(probs, i);
            const char *code = kt_json_string(kt_json_get(p, "code"), "");
            const char *model = kt_json_string(kt_json_get(p, "model"), "");
            if (strcmp(kt_json_string(kt_json_get(p, "severity"), "info"), sev[k]) != 0) continue;
            kt_sb_printf(&sb, "   %s: %s  [%s]\n", model[0] ? model : "-",
                         kt_json_string(kt_json_get(p, "message"), code), code);
            shown++;
        }
    }
    if (!shown) kt_sb_append(&sb, "No problems found.\n");
    return kt_sb_take(&sb);
}
