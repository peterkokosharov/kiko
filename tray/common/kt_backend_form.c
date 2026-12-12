/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 */
#include "kt_backend_form.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "kt_util.h"

struct kt_bklist {
    kt_bk *v;
    int    n;
};

static void copy(char *dst, size_t sz, const char *src) { snprintf(dst, sz, "%s", src ? src : ""); }

static void trim_copy(char *dst, size_t sz, const char *src)
{
    const char *s = src ? src : "", *end;
    size_t n;
    while (*s == ' ' || *s == '\t' || *s == '\r' || *s == '\n') s++;
    end = s + strlen(s);
    while (end > s && (end[-1] == ' ' || end[-1] == '\t' || end[-1] == '\r' || end[-1] == '\n')) end--;
    n = (size_t)(end - s);
    if (!sz) return;
    if (n >= sz) n = sz - 1;
    memcpy(dst, s, n);
    dst[n] = '\0';
}

static int ieq(const char *a, const char *b) { return kt_strncasecmp(a, b, strlen(a) + 1) == 0 && strlen(a) == strlen(b); }

/* ---------------------------------------------------------------- the list */

static void fill_bk(kt_bk *b, const kt_json *j)
{
    const kt_json *v;
    memset(b, 0, sizeof *b);
    copy(b->name, sizeof b->name, kt_json_string(kt_json_get(j, "name"), ""));
    copy(b->kind, sizeof b->kind, kt_json_string(kt_json_get(j, "kind"), ""));
    copy(b->provider_type, sizeof b->provider_type, kt_json_string(kt_json_get(j, "provider_type"), ""));
    copy(b->base_url, sizeof b->base_url, kt_json_string(kt_json_get(j, "base_url"), ""));
    copy(b->profile, sizeof b->profile, kt_json_string(kt_json_get(j, "profile"), ""));
    copy(b->key_ref, sizeof b->key_ref, kt_json_string(kt_json_get(j, "key_ref"), ""));
    copy(b->launcher, sizeof b->launcher, kt_json_string(kt_json_get(j, "launcher"), ""));
    copy(b->vendor, sizeof b->vendor, kt_json_string(kt_json_get(j, "vendor"), ""));
    copy(b->status, sizeof b->status, kt_json_string(kt_json_get(j, "status"), ""));
    copy(b->status_error, sizeof b->status_error, kt_json_string(kt_json_get(j, "status_error"), ""));
    copy(b->note, sizeof b->note, kt_json_string(kt_json_get(j, "note"), ""));
    copy(b->config_dir, sizeof b->config_dir, kt_json_string(kt_json_get(j, "config_dir"), ""));
    v = kt_json_get(j, "port");
    b->port = kt_json_is_number(v) ? (int)kt_json_number(v, -1.0) : -1;
    v = kt_json_get(j, "status_ms");
    b->status_ms = kt_json_is_number(v) ? (int)kt_json_number(v, -1.0) : -1;
    b->models = (int)kt_json_number(kt_json_get(j, "models"), 0.0);
    b->managed = kt_json_bool(kt_json_get(j, "managed"), 0);
    b->autostart = kt_json_bool(kt_json_get(j, "autostart"), 0);
    b->enabled = kt_json_bool(kt_json_get(j, "enabled"), 1);
    b->confidential_ok = kt_json_bool(kt_json_get(j, "confidential_ok"), 1);
    b->allow_env_keys = kt_json_bool(kt_json_get(j, "allow_env_keys"), 0);
    b->key_present = kt_json_bool(kt_json_get(j, "key_present"), 0);
    b->key_legacy = kt_json_bool(kt_json_get(j, "key_legacy"), 0);
}

kt_bklist *kt_bk_list_parse(const kt_json *arr)
{
    size_t i, n = kt_json_count(arr);
    kt_bklist *l = (kt_bklist *)calloc(1, sizeof *l);
    if (!l) return NULL;
    if (n > 0) {
        l->v = (kt_bk *)calloc(n, sizeof *l->v);
        if (!l->v) { free(l); return NULL; }
    }
    for (i = 0; i < n; i++) {
        const kt_json *j = kt_json_at(arr, i);
        if (!kt_json_string(kt_json_get(j, "name"), "")[0]) continue;
        fill_bk(&l->v[l->n++], j);
    }
    return l;
}

void kt_bk_list_free(kt_bklist *l)
{
    if (!l) return;
    free(l->v);
    free(l);
}

int kt_bk_list_count(const kt_bklist *l) { return l ? l->n : 0; }
const kt_bk *kt_bk_list_get(const kt_bklist *l, int row) { return (l && row >= 0 && row < l->n) ? &l->v[row] : NULL; }

int kt_bk_list_find(const kt_bklist *l, const char *name)
{
    int i;
    for (i = 0; l && name && i < l->n; i++)
        if (strcmp(l->v[i].name, name) == 0) return i;
    return -1;
}

static int contains_ci(const char *hay, const char *needle)
{
    size_t i, j, n = strlen(needle);
    if (!n) return 1;
    for (i = 0; hay[i]; i++) {
        for (j = 0; j < n && hay[i + j]; j++)
            if (tolower((unsigned char)hay[i + j]) != tolower((unsigned char)needle[j])) break;
        if (j == n) return 1;
    }
    return 0;
}

int kt_bk_matches(const kt_bk *b, const char *filter)
{
    char needle[96];
    trim_copy(needle, sizeof needle, filter);
    if (!needle[0]) return 1;
    return contains_ci(b->name, needle) || contains_ci(b->kind, needle) || contains_ci(b->profile, needle)
           || contains_ci(b->base_url, needle);
}

/* ---------------------------------------------------------------- cells */

static const char *const COLS[KT_BK_NCOLS] = { "Name", "Kind", "Profile", "Address", "Key", "Status", "Models" };

const char *kt_bk_column_name(int col) { return (col >= 0 && col < KT_BK_NCOLS) ? COLS[col] : ""; }

static int is_local_kind(const kt_bk *b) { return strcmp(b->kind, "cli_gateway") == 0 || strcmp(b->kind, "local_proxy") == 0; }

static void status_text(const kt_bk *b, char *buf, size_t sz)
{
    if (!b->enabled) { copy(buf, sz, "disabled"); return; }
    if (!b->status[0]) { copy(buf, sz, "-"); return; }
    if (strcmp(b->status, "ok") == 0) {
        if (b->status_ms >= 0) snprintf(buf, sz, "ok %d ms", b->status_ms);
        else copy(buf, sz, "ok");
        return;
    }
    if (b->status_error[0]) snprintf(buf, sz, "%s: %.60s", b->status, b->status_error);
    else copy(buf, sz, b->status);
}

void kt_bk_cell(const kt_bk *b, int col, char *buf, size_t sz)
{
    if (!sz) return;
    buf[0] = '\0';
    switch (col) {
    case 0: copy(buf, sz, b->name); break;
    case 1: copy(buf, sz, b->kind); break;
    case 2: snprintf(buf, sz, "%s%s", b->profile[0] ? b->profile : "-", b->confidential_ok ? "" : " !c"); break;
    case 3: {
        const char *u = b->base_url;
        if (is_local_kind(b) && b->port > 0) { snprintf(buf, sz, "127.0.0.1:%d", b->port); break; }
        if (strncmp(u, "https://", 8) == 0) u += 8;
        else if (strncmp(u, "http://", 7) == 0) u += 7;
        snprintf(buf, sz, "%.60s", u);
        break;
    }
    case 4:
        if (!b->key_ref[0]) copy(buf, sz, "-");
        else if (b->key_present) copy(buf, sz, b->key_legacy ? "present (old)" : "present");
        else copy(buf, sz, "missing");
        break;
    case 5: status_text(b, buf, sz); break;
    case 6: snprintf(buf, sz, "%d", b->models); break;
    default: break;
    }
}

void kt_bk_describe(const kt_bk *b, char *buf, size_t sz)
{
    char st[96];
    status_text(b, st, sizeof st);
    snprintf(buf, sz, "%s: %s%s, status %s, %d model%s%s%s", b->name, b->kind, b->managed ? " (managed)" : "", st,
             b->models, b->models == 1 ? "" : "s", b->note[0] ? ". " : "", b->note);
}

static const char *const CATALOGUE[] = { "nvidia", "gemini", "groq", "openai", "openrouter", "opencode", "claude-comp",
                                         "claude-personal" };

int kt_bk_catalogue_count(void) { return (int)(sizeof CATALOGUE / sizeof CATALOGUE[0]); }
const char *kt_bk_catalogue_name(int i) { return (i >= 0 && i < kt_bk_catalogue_count()) ? CATALOGUE[i] : ""; }

/* ---------------------------------------------------------------- the form */

void kt_bk_form_new(kt_bk_form *f)
{
    memset(f, 0, sizeof *f);
    copy(f->kind, sizeof f->kind, "openai_compat");
    f->confidential_ok = 1;
    f->enabled = 1;
}

void kt_bk_form_from(const kt_bk *b, kt_bk_form *f)
{
    memset(f, 0, sizeof *f);
    copy(f->orig, sizeof f->orig, b->name);
    copy(f->name, sizeof f->name, b->name);
    copy(f->kind, sizeof f->kind, b->kind);
    copy(f->provider_type, sizeof f->provider_type, b->provider_type);
    copy(f->base_url, sizeof f->base_url, b->base_url);
    copy(f->profile, sizeof f->profile, b->profile);
    copy(f->key, sizeof f->key, b->key_ref);
    copy(f->launcher, sizeof f->launcher, b->launcher);
    if (b->port > 0) snprintf(f->port, sizeof f->port, "%d", b->port);
    copy(f->note, sizeof f->note, b->note);
    f->confidential_ok = b->confidential_ok;
    f->allow_env_keys = b->allow_env_keys;
    f->managed = b->managed;
    f->autostart = b->autostart;
    f->enabled = b->enabled;
}

void kt_bk_key_ref(const kt_bk_form *f, char *out, size_t sz)
{
    char key[112], prof[16];
    size_t i;
    if (!sz) return;
    trim_copy(key, sizeof key, f->key);
    if (!key[0]) { out[0] = '\0'; return; }
    if (strchr(key, '/') || strchr(key, ':') || !f->profile[0]) { copy(out, sz, key); return; }
    copy(prof, sizeof prof, f->profile);
    for (i = 0; prof[i]; i++) prof[i] = (char)tolower((unsigned char)prof[i]);
    snprintf(out, sz, "/%s/%s", prof, key);
}

static int name_ok(const char *s)
{
    size_t i, n = strlen(s);
    if (n < 1 || n > 32 || !(s[0] >= 'a' && s[0] <= 'z')) return 0;
    for (i = 1; i < n; i++)
        if (!((s[i] >= 'a' && s[i] <= 'z') || (s[i] >= '0' && s[i] <= '9') || s[i] == '-')) return 0;
    return 1;
}

static int key_name_ok(const char *s)
{
    size_t i, n = strlen(s);
    if (n < 1 || n > 64) return 0;
    for (i = 0; i < n; i++) {
        char c = s[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || c == '_' || (i > 0 && c >= '0' && c <= '9'))) return 0;
    }
    return 1;
}

/* host of "scheme://host[:port]/path"; "" when there is none */
static void host_of(const char *url, char *host, size_t sz)
{
    const char *p = strstr(url, "://"), *e;
    size_t n;
    host[0] = '\0';
    if (!p) return;
    p += 3;
    if (*p == '[') {
        e = strchr(p, ']');
        if (!e) return;
        p++;
        n = (size_t)(e - p);
    } else {
        e = p;
        while (*e && *e != ':' && *e != '/' && *e != '?' && *e != '#') e++;
        n = (size_t)(e - p);
    }
    if (n >= sz) n = sz - 1;
    memcpy(host, p, n);
    host[n] = '\0';
}

static int is_loopback(const char *url)
{
    char h[64];
    host_of(url, h, sizeof h);
    return ieq(h, "127.0.0.1") || ieq(h, "localhost") || strcmp(h, "::1") == 0;
}

static int check_key(const kt_bk_form *f, char *err, size_t esz)
{
    char ref[112], pbuf[16];
    const char *name, *p;
    int path = 0;
    size_t i;
    kt_bk_key_ref(f, ref, sizeof ref);
    if (!ref[0]) return 0;
    p = ref;
    if (strncmp(p, "keystore:/", 10) == 0) p += 9;
    if (*p == '/') {
        const char *q = strchr(p + 1, '/');
        size_t pl;
        if (!q || strchr(q + 1, '/')) goto bad_path;
        pl = (size_t)(q - p - 1);
        if (pl >= sizeof pbuf) goto bad_path;
        memcpy(pbuf, p + 1, pl);
        pbuf[pl] = '\0';
        for (i = 0; pbuf[i]; i++) pbuf[i] = (char)tolower((unsigned char)pbuf[i]);
        if (strcmp(pbuf, "work") && strcmp(pbuf, "personal") && strcmp(pbuf, "free")) goto bad_path;
        name = q + 1;
        path = 1;
    } else {
        const char *c = strchr(p, ':');
        if (c) {
            size_t sl = (size_t)(c - p);
            if (!((sl == 3 && strncmp(p, "env", 3) == 0) || (sl == 8 && strncmp(p, "keystore", 8) == 0)
                  || (sl == 6 && strncmp(p, "dotenv", 6) == 0))) {
                snprintf(err, esz, "The key source must be env, keystore or dotenv (or a path /<profile>/NAME).");
                return 1;
            }
            name = c + 1;
        } else {
            name = p;
        }
    }
    if (!key_name_ok(name)) {
        snprintf(err, esz, "The key NAME may use only letters, digits and _ (at most 64, not starting with a digit), "
                           "for example NVIDIA_API_KEY. Never paste the key itself here.");
        return 1;
    }
    if (path) {
        char want[16];
        copy(want, sizeof want, f->profile);
        for (i = 0; want[i]; i++) want[i] = (char)tolower((unsigned char)want[i]);
        if (strcmp(want, pbuf) != 0) {
            snprintf(err, esz, "The key path names profile %s, the backend is %s.", pbuf,
                     f->profile[0] ? f->profile : "without a profile");
            return 1;
        }
    } else if (f->profile[0] && !f->allow_env_keys) {
        snprintf(err, esz, "A %s backend accepts only a keystore path /%s/NAME unless \"Allow env keys\" is ticked.",
                 f->profile, "<profile>");
        return 1;
    }
    return 0;
bad_path:
    snprintf(err, esz, "A key path is /<profile>/NAME with profile work, personal or free.");
    return 1;
}

static int check_conn(const kt_bk_form *f, char *err, size_t esz, int *field)
{
    int kind_loop = strcmp(f->kind, "cli_gateway") == 0 || strcmp(f->kind, "local_proxy") == 0;
    char base[240];
    trim_copy(base, sizeof base, f->base_url);
    if (strcmp(f->kind, "provider") != 0 || base[0]) {
        if (!base[0]) { snprintf(err, esz, "The base URL is required (for example https://api.example.com/v1)."); *field = KT_BK_F_URL; return 1; }
        if (strncmp(base, "http://", 7) != 0 && strncmp(base, "https://", 8) != 0) {
            snprintf(err, esz, "The base URL must start with http:// or https://."); *field = KT_BK_F_URL; return 1;
        }
    }
    if (strcmp(f->kind, "openai_compat") == 0 && base[0] && (is_loopback(base) || strncmp(base, "https://", 8) != 0)) {
        snprintf(err, esz, "An openai_compat backend needs an https URL (use local_proxy for loopback).");
        *field = KT_BK_F_URL;
        return 1;
    }
    if (kind_loop && base[0] && !is_loopback(base)) {
        snprintf(err, esz, "A %s backend must be on loopback (127.0.0.1).", f->kind);
        *field = KT_BK_F_URL;
        return 1;
    }
    if (f->managed) {
        long v = 0;
        char pt[12], *end;
        trim_copy(pt, sizeof pt, f->port);
        if (strcmp(f->kind, "cli_gateway") != 0) {
            snprintf(err, esz, "Only a cli_gateway backend can be managed."); *field = KT_BK_F_KIND; return 1;
        }
        if (strcmp(f->launcher, "cgw") != 0) {
            snprintf(err, esz, "The launcher of a managed backend must be cgw."); *field = KT_BK_F_LAUNCHER; return 1;
        }
        if (pt[0]) {
            v = strtol(pt, &end, 10);
            if (*end || v < 1024 || v > 65535) {
                snprintf(err, esz, "The port must be a number from 1024 to 65535."); *field = KT_BK_F_PORT; return 1;
            }
        }
    }
    return 0;
}

int kt_bk_validate(const kt_bk_form *f, const kt_bklist *list, char *err, size_t esz)
{
    char dummy[4], nt[512];
    int fld = 0;
    size_t i;
    if (!err || !esz) { err = dummy; esz = sizeof dummy; }
    err[0] = '\0';
    if (!f->orig[0]) {
        if (!f->name[0]) { snprintf(err, esz, "Please type a name for the backend."); return KT_BK_F_NAME; }
        if (!name_ok(f->name)) {
            snprintf(err, esz, "The name may use only lower case letters, digits and - (1 to 32), starting with a letter.");
            return KT_BK_F_NAME;
        }
        if (kt_bk_list_find(list, f->name) >= 0) {
            snprintf(err, esz, "A backend called %s already exists. Please choose another name.", f->name);
            return KT_BK_F_NAME;
        }
        if (f->from_catalogue) return KT_BK_OK;       /* kiko fills the rest and checks it */
    }
    if (strcmp(f->kind, "provider") && strcmp(f->kind, "openai_compat") && strcmp(f->kind, "local_proxy")
        && strcmp(f->kind, "cli_gateway")) {
        snprintf(err, esz, "The kind must be one of provider, openai_compat, local_proxy, cli_gateway.");
        return KT_BK_F_KIND;
    }
    for (i = 0; f->provider_type[i]; i++)
        if (!(islower((unsigned char)f->provider_type[i]) || f->provider_type[i] == '_' || isdigit((unsigned char)f->provider_type[i]))) {
            snprintf(err, esz, "The provider type is a built-in provider name such as nvidia or openrouter.");
            return KT_BK_F_PTYPE;
        }
    if (f->profile[0] && strcmp(f->profile, "WORK") && strcmp(f->profile, "PERSONAL") && strcmp(f->profile, "FREE")) {
        snprintf(err, esz, "The profile must be WORK, PERSONAL, FREE or empty.");
        return KT_BK_F_PROFILE;
    }
    if (check_conn(f, err, esz, &fld)) return fld;
    if (!strcmp(f->profile, "WORK") && !f->confidential_ok) {
        snprintf(err, esz, "A backend that may log or train on data (Confidential OK off) cannot have profile WORK.");
        return KT_BK_F_CONF;
    }
    if (check_key(f, err, esz)) return KT_BK_F_KEY;
    trim_copy(nt, sizeof nt, f->note);
    for (i = 0; nt[i]; i++)
        if ((unsigned char)nt[i] < 32) { snprintf(err, esz, "The note must be one line."); return KT_BK_F_NOTE; }
    if (strlen(nt) > 500) { snprintf(err, esz, "The note may have at most 500 characters."); return KT_BK_F_NOTE; }
    return KT_BK_OK;
}

/* ---------------------------------------------------------------- bodies */

static char *print_free(kt_json *obj)
{
    char *s = obj ? cJSON_PrintUnformatted(obj) : NULL;
    char *out = s ? kt_strdup(s) : NULL;
    if (s) cJSON_free(s);
    cJSON_Delete(obj);
    return out;
}

/* text field: absent when equal to before; null when cleared; the text otherwise. */
static void put_text(kt_json *o, const char *key, const char *now, const char *before, int create)
{
    char a[512], b[512];
    trim_copy(a, sizeof a, now);
    trim_copy(b, sizeof b, before);
    if (create) { if (a[0]) cJSON_AddStringToObject(o, key, a); return; }
    if (strcmp(a, b) == 0) return;
    if (a[0]) cJSON_AddStringToObject(o, key, a);
    else cJSON_AddNullToObject(o, key);
}

static void put_port(kt_json *o, const char *now, const char *before, int create)
{
    char a[12], b[12];
    trim_copy(a, sizeof a, now);
    trim_copy(b, sizeof b, before);
    if (create && !a[0]) return;
    if (!create && strcmp(a, b) == 0) return;
    if (a[0]) cJSON_AddNumberToObject(o, "port", (double)atoi(a));
    else cJSON_AddNullToObject(o, "port");
}

static void put_flag(kt_json *o, const char *key, int now, const int *before)
{
    if (before && (now != 0) == (*before != 0)) return;
    cJSON_AddBoolToObject(o, key, now != 0);
}

static char *body(const kt_bk_form *now, const kt_bk_form *before)
{
    kt_json *o = cJSON_CreateObject();
    int create = before == NULL;
    char kref[112], bref[112];
    if (!o) return NULL;
    if (create) {
        cJSON_AddStringToObject(o, "name", now->name);
        if (now->from_catalogue) {
            cJSON_AddTrueToObject(o, "from_catalogue");
            return print_free(o);
        }
    }
    if (create || strcmp(now->kind, before->kind) != 0) cJSON_AddStringToObject(o, "kind", now->kind);
    put_text(o, "provider_type", now->provider_type, before ? before->provider_type : "", create);
    put_text(o, "base_url", now->base_url, before ? before->base_url : "", create);
    kt_bk_key_ref(now, kref, sizeof kref);
    if (before) kt_bk_key_ref(before, bref, sizeof bref); else bref[0] = '\0';
    put_text(o, "key_ref", kref, bref, create);
    put_text(o, "profile", now->profile, before ? before->profile : "", create);
    put_text(o, "launcher", now->launcher, before ? before->launcher : "", create);
    put_port(o, now->port, before ? before->port : "", create);
    put_text(o, "note", now->note, before ? before->note : "", create);
    put_flag(o, "confidential_ok", now->confidential_ok, before ? &before->confidential_ok : NULL);
    put_flag(o, "allow_env_keys", now->allow_env_keys, before ? &before->allow_env_keys : NULL);
    put_flag(o, "managed", now->managed, before ? &before->managed : NULL);
    put_flag(o, "autostart", now->autostart, before ? &before->autostart : NULL);
    put_flag(o, "enabled", now->enabled, before ? &before->enabled : NULL);
    return print_free(o);
}

char *kt_bk_create_body(const kt_bk_form *f) { return body(f, NULL); }
char *kt_bk_update_body(const kt_bk_form *now, const kt_bk_form *before) { return body(now, before); }
