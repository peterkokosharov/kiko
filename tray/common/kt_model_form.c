/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-opus-5-5
 */
#include "kt_model_form.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "kt_json.h"
#include "kt_util.h"

#define TOKENS_MAX 100000000LL   /* 100M tokens: anything above is a typing error */

static void copy(char *dst, size_t sz, const char *src)
{
    snprintf(dst, sz, "%s", src ? src : "");
}

/* trimmed copy (spaces, tabs, CR, LF at both ends) */
static void copy_trim(char *dst, size_t sz, const char *src)
{
    const char *s = src ? src : "", *end;
    size_t n;
    while (*s == ' ' || *s == '\t' || *s == '\r' || *s == '\n') s++;
    end = s + strlen(s);
    while (end > s && (end[-1] == ' ' || end[-1] == '\t' || end[-1] == '\r' || end[-1] == '\n')) end--;
    n = (size_t)(end - s);
    if (sz == 0) return;
    if (n >= sz) n = sz - 1;
    memcpy(dst, s, n);
    dst[n] = '\0';
}

void kt_mf_new(kt_model_form *f)
{
    memset(f, 0, sizeof *f);
    copy(f->roles, sizeof f->roles, "SONNET");
    f->enabled = 1;
    f->ping = 1;
}

static void fmt_number(const kt_json *j, char *buf, size_t sz)
{
    if (kt_json_is_number(j) && kt_json_number(j, 0.0) > 0) snprintf(buf, sz, "%.0f", kt_json_number(j, 0.0));
    else if (sz) buf[0] = '\0';
}

int kt_mf_from_edit(const kt_edit *e, int row, kt_model_form *f)
{
    const kt_json *m = kt_edit_model_json(e, row);
    const kt_json *own;
    char roles[KT_MF_ROLES_LEN];
    size_t i, n;
    if (!m) return -1;
    kt_mf_new(f);
    copy(f->orig, sizeof f->orig, kt_edit_model_name(e, row));
    copy(f->alias, sizeof f->alias, f->orig);
    copy(f->upstream, sizeof f->upstream, kt_json_string(kt_json_get(m, "upstream_model"), ""));
    copy(f->backend, sizeof f->backend, kt_json_string(kt_json_get(m, "backend"), ""));
    copy(f->profile, sizeof f->profile, kt_json_string(kt_json_get(m, "profile"), ""));
    /* own_key_ref (kiko 2026-11-29+): the model's own key, null = the backend's; older kikos: the effective key_ref */
    own = kt_json_get(m, "own_key_ref");
    copy(f->key_name, sizeof f->key_name,
         kt_mf_ref_name(own ? kt_json_string(own, "") : kt_json_string(kt_json_get(m, "key_ref"), "")));
    fmt_number(kt_json_get(m, "context_window"), f->context, sizeof f->context);
    fmt_number(kt_json_get(m, "max_output"), f->maxout, sizeof f->maxout);
    copy(roles, sizeof roles, kt_edit_roles_text(e, row));      /* "OPUS, EYES": the selection, primary first */
    for (i = 0, n = 0; roles[i]; i++)
        if (roles[i] != ' ') roles[n++] = roles[i];
    roles[n] = '\0';
    if (roles[0]) copy(f->roles, sizeof f->roles, roles);
    f->enabled = kt_edit_enabled(e, row);
    f->ping = 1;
    return 0;
}

int kt_mf_backends(const kt_edit *e, kt_mf_backend *out, int max)
{
    const kt_json *arr = kt_edit_backends_json(e);
    size_t i, n = kt_json_count(arr);
    int k = 0;
    for (i = 0; i < n && k < max; i++) {
        const kt_json *b = kt_json_at(arr, i);
        const char *name = kt_json_string(kt_json_get(b, "name"), "");
        if (!name[0] || strlen(name) >= sizeof out[k].name) continue;
        memset(&out[k], 0, sizeof out[k]);
        copy(out[k].name, sizeof out[k].name, name);
        copy(out[k].profile, sizeof out[k].profile, kt_json_string(kt_json_get(b, "profile"), ""));
        copy(out[k].key_name, sizeof out[k].key_name, kt_mf_ref_name(kt_json_string(kt_json_get(b, "key_ref"), "")));
        out[k].key_present = kt_json_bool(kt_json_get(b, "key_present"), 0);
        k++;
    }
    return k;
}

/* ---------------------------------------------------------------- small checks */

int kt_mf_parse_tokens(const char *text, long long *out)
{
    char buf[32];
    size_t i, n = 0;
    double v, mult = 1.0;
    char *end;
    const char *s = text ? text : "";
    *out = 0;
    for (i = 0; s[i]; i++) {                     /* drop spaces and digit group marks: "128 000", "128_000" */
        if (s[i] == ' ' || s[i] == '\t' || s[i] == '_' || s[i] == ',') continue;
        if (n + 1 >= sizeof buf) return -1;
        buf[n++] = s[i];
    }
    buf[n] = '\0';
    if (n == 0) return 0;
    if (buf[n - 1] == 'k' || buf[n - 1] == 'K') mult = 1000.0;
    else if (buf[n - 1] == 'm' || buf[n - 1] == 'M') mult = 1000000.0;
    if (mult > 1.0) buf[--n] = '\0';
    if (n == 0 || !isdigit((unsigned char)buf[0])) return -1;
    for (i = 0; i < n; i++)
        if (!isdigit((unsigned char)buf[i]) && !(buf[i] == '.' && mult > 1.0)) return -1;
    v = strtod(buf, &end) * mult;
    if (*end != '\0' || v < 1.0 || v > (double)TOKENS_MAX || v != (double)(long long)v) return -1;
    *out = (long long)v;
    return 0;
}

static int name_char(char c, int first)
{
    if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || c == '_') return 1;
    return !first && c >= '0' && c <= '9';
}

int kt_mf_check_key_name(const char *name, char *err, size_t esz)
{
    size_t i, n = name ? strlen(name) : 0;
    for (i = 0; i < n; i++)
        if (!name_char(name[i], i == 0)) break;
    if (n <= 64 && i == n) return 0;
    if (err && esz)
        snprintf(err, esz, "The key NAME may use only letters, digits and _ (at most 64, not starting with a digit), "
                           "for example NVIDIA_API_KEY. Never paste the key itself here.");
    return -1;
}

const char *kt_mf_ref_name(const char *ref)
{
    const char *p;
    if (!ref) return "";
    p = strrchr(ref, '/');                       /* "/free/NAME", "keystore:/free/NAME" */
    if (p) return p + 1;
    p = strchr(ref, ':');                        /* "env:NAME", "keystore:NAME", "dotenv:NAME" */
    return p ? p + 1 : ref;
}

void kt_mf_key_ref(const kt_model_form *f, char *out, size_t sz)
{
    char prof[16];
    size_t i;
    if (!sz) return;
    if (!f->key_name[0]) { out[0] = '\0'; return; }
    copy(prof, sizeof prof, f->profile);
    for (i = 0; prof[i]; i++) prof[i] = (char)tolower((unsigned char)prof[i]);
    if (prof[0]) snprintf(out, sz, "/%s/%s", prof, f->key_name);
    else snprintf(out, sz, "%s", f->key_name);
}

/* model name = [A-Za-z0-9._:-]{1,64}, not only dots (as the server's alias rule; no "/") */
static int alias_ok(const char *s)
{
    size_t i, n = strlen(s);
    if (n == 0 || n > 64 || strspn(s, ".") == n) return 0;
    for (i = 0; i < n; i++) {
        char c = s[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '.' || c == '_'
              || c == ':' || c == '-')) return 0;
    }
    return 1;
}

static int upstream_ok(const char *s)
{
    size_t i, n = strlen(s);
    if (n == 0 || n > 200) return 0;
    for (i = 0; i < n; i++)
        if ((unsigned char)s[i] <= ' ' || s[i] == 0x7f) return 0;
    return 1;
}

static int check_names(const kt_model_form *f, const kt_edit *e, char *err, size_t esz)
{
    if (!f->alias[0]) { snprintf(err, esz, "Please type a name for the model."); return KT_MF_F_ALIAS; }
    if (!alias_ok(f->alias)) {
        snprintf(err, esz, "The name may use only letters, digits and . _ : - (no spaces, no /), at most 64.");
        return KT_MF_F_ALIAS;
    }
    if (e && strcmp(f->alias, f->orig) != 0 && kt_edit_find(e, f->alias) >= 0) {
        snprintf(err, esz, "A model called %s already exists. Please choose another name.", f->alias);
        return KT_MF_F_ALIAS;
    }
    if (!f->upstream[0]) {
        snprintf(err, esz, "Please type the upstream model id (the provider's own name of the model).");
        return KT_MF_F_UPSTREAM;
    }
    if (!upstream_ok(f->upstream)) {
        snprintf(err, esz, "The upstream model id must not contain spaces (at most 200 characters).");
        return KT_MF_F_UPSTREAM;
    }
    if (!f->backend[0]) { snprintf(err, esz, "Please choose a backend."); return KT_MF_F_BACKEND; }
    return KT_MF_OK;
}

int kt_mf_validate(const kt_model_form *f, const kt_edit *e, char *err, size_t esz)
{
    long long ctx, mx;
    char dummy[4];
    int bad;
    if (!err || !esz) { err = dummy; esz = sizeof dummy; }
    err[0] = '\0';
    if ((bad = check_names(f, e, err, esz)) != KT_MF_OK) return bad;
    if (kt_mf_check_key_name(f->key_name, err, esz) != 0) return KT_MF_F_KEY;
    if (kt_mf_parse_tokens(f->context, &ctx) != 0) {
        snprintf(err, esz, "Context must be a number of tokens, for example 128000 or 128k (empty = not known).");
        return KT_MF_F_CONTEXT;
    }
    if (kt_mf_parse_tokens(f->maxout, &mx) != 0) {
        snprintf(err, esz, "Max out must be a number of tokens, for example 8000 or 8k (empty = not known).");
        return KT_MF_F_MAXOUT;
    }
    if (ctx > 0 && mx > ctx) { snprintf(err, esz, "Max out cannot be larger than Context."); return KT_MF_F_MAXOUT; }
    if (!f->roles[0]) { snprintf(err, esz, "Please tick at least one role."); return KT_MF_F_ROLES; }
    return KT_MF_OK;
}

/* ---------------------------------------------------------------- roles */

int kt_mf_has_role(const kt_model_form *f, const char *cls)
{
    const char *p = f->roles;
    size_t n = cls ? strlen(cls) : 0;
    if (!n) return 0;
    while (*p) {
        const char *c = strchr(p, ',');
        size_t len = c ? (size_t)(c - p) : strlen(p);
        if (len == n && strncmp(p, cls, n) == 0) return 1;
        if (!c) break;
        p = c + 1;
    }
    return 0;
}

void kt_mf_primary(const kt_model_form *f, char *buf, size_t sz)
{
    const char *c = strchr(f->roles, ',');
    size_t len = c ? (size_t)(c - f->roles) : strlen(f->roles);
    if (!sz) return;
    if (len >= sz) len = sz - 1;
    memcpy(buf, f->roles, len);
    buf[len] = '\0';
}

int kt_mf_set_roles(kt_model_form *f, const char *const *classes, const unsigned char *ticks, int n)
{
    char prim[64], out[KT_MF_ROLES_LEN];
    int i, p = -1;
    kt_sb sb;
    char *s;
    kt_mf_primary(f, prim, sizeof prim);
    for (i = 0; i < n; i++)
        if (ticks[i] && strcmp(classes[i], prim) == 0) p = i;
    for (i = 0; i < n && p < 0; i++)
        if (ticks[i]) p = i;
    if (p < 0) { f->roles[0] = '\0'; return -1; }
    kt_sb_init(&sb);
    kt_sb_append(&sb, classes[p]);
    for (i = 0; i < n; i++)
        if (ticks[i] && i != p) kt_sb_printf(&sb, ",%s", classes[i]);
    s = kt_sb_take(&sb);
    copy(out, sizeof out, s);
    free(s);
    copy(f->roles, sizeof f->roles, out);
    return 0;
}

/* ---------------------------------------------------------------- JSON bodies */

static int add_roles(kt_json *obj, const char *roles)
{
    kt_json *arr = cJSON_AddArrayToObject(obj, "roles");
    char buf[KT_MF_ROLES_LEN], *p, *c;
    if (!arr) return -1;
    copy(buf, sizeof buf, roles);
    for (p = buf; *p; p = c + 1) {
        c = strchr(p, ',');
        if (c) *c = '\0';
        if (*p) cJSON_AddItemToArray(arr, cJSON_CreateString(p));
        if (!c) break;
    }
    return 0;
}

/* tokens field: absent when unchanged; null when cleared; a number otherwise.  -1 = does not parse. */
static int add_tokens(kt_json *obj, const char *key, const char *now, const char *before, int always)
{
    long long a, b = 0;
    if (kt_mf_parse_tokens(now, &a) != 0) return -1;
    if (before && kt_mf_parse_tokens(before, &b) != 0) b = -1;
    if (!always && a == b) return 0;
    if (a > 0) cJSON_AddNumberToObject(obj, key, (double)a);
    else if (!always) cJSON_AddNullToObject(obj, key);
    return 0;
}

static char *print_free(kt_json *obj)
{
    char *s = obj ? cJSON_PrintUnformatted(obj) : NULL;
    char *out = s ? kt_strdup(s) : NULL;
    if (s) cJSON_free(s);
    cJSON_Delete(obj);
    return out;
}

char *kt_mf_create_body(const kt_model_form *f)
{
    kt_json *o = cJSON_CreateObject();
    char ref[112];
    if (!o) return NULL;
    cJSON_AddStringToObject(o, "alias", f->alias);
    cJSON_AddStringToObject(o, "backend", f->backend);
    cJSON_AddStringToObject(o, "upstream_model", f->upstream);
    kt_mf_key_ref(f, ref, sizeof ref);
    if (add_roles(o, f->roles) != 0 || add_tokens(o, "context_window", f->context, NULL, 1) != 0
        || add_tokens(o, "max_output", f->maxout, NULL, 1) != 0) {
        cJSON_Delete(o);
        return NULL;
    }
    if (ref[0]) cJSON_AddStringToObject(o, "key_ref", ref);
    return print_free(o);
}

char *kt_mf_update_body(const kt_model_form *now, const kt_model_form *before, int *retarget)
{
    kt_json *o = cJSON_CreateObject();
    int rt = strcmp(now->backend, before->backend) != 0 || strcmp(now->upstream, before->upstream) != 0;
    char ref[112];
    if (retarget) *retarget = rt;
    if (!o) return NULL;
    if (strcmp(now->alias, before->alias) != 0) cJSON_AddStringToObject(o, "alias", now->alias);
    if (strcmp(now->backend, before->backend) != 0) cJSON_AddStringToObject(o, "backend", now->backend);
    if (strcmp(now->upstream, before->upstream) != 0) cJSON_AddStringToObject(o, "upstream_model", now->upstream);
    /* a moved model forgets its own key unless one is sent (kiko then uses the new backend's key) */
    if (strcmp(now->key_name, before->key_name) != 0 || (rt && now->key_name[0])) {
        kt_mf_key_ref(now, ref, sizeof ref);
        cJSON_AddStringToObject(o, "key_ref", ref);
    }
    if (strcmp(now->roles, before->roles) != 0 && add_roles(o, now->roles) != 0) { cJSON_Delete(o); return NULL; }
    if (add_tokens(o, "context_window", now->context, before->context, 0) != 0
        || add_tokens(o, "max_output", now->maxout, before->maxout, 0) != 0) {
        cJSON_Delete(o);
        return NULL;
    }
    if (before->enabled && !now->enabled) cJSON_AddFalseToObject(o, "enabled");   /* enabling pings: a separate call */
    return print_free(o);
}

/* ---------------------------------------------------------------- search */

static int contains_ci(const char *hay, const char *needle)
{
    size_t i, j, n = strlen(needle);
    if (n == 0) return 1;
    for (i = 0; hay[i]; i++) {
        for (j = 0; j < n && hay[i + j]; j++)
            if (tolower((unsigned char)hay[i + j]) != tolower((unsigned char)needle[j])) break;
        if (j == n) return 1;
    }
    return 0;
}

int kt_mf_matches(const kt_model_form *f, const char *filter)
{
    char needle[96];
    copy_trim(needle, sizeof needle, filter);
    if (!needle[0]) return 1;
    return contains_ci(f->alias, needle) || contains_ci(f->upstream, needle) || contains_ci(f->backend, needle)
           || contains_ci(f->roles, needle);
}
