/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-opus-5-5
 * kt_exchange.h - the shared logic of the "Export / Import" window (same texts and rules as the tk tray,
 * tray/tk/exchange.py): formats, file names, the import query, the dry-run / import report and the doctor report as
 * text lines.  No GUI, no HTTP: the presenter runs the calls, every native view shows what these return.
 *
 * Key values never travel: the server writes key NAMES only into an export and refuses an import that carries one.
 */
#ifndef KT_EXCHANGE_H
#define KT_EXCHANGE_H

#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

struct cJSON;

/* Formats in display order: index 0..KT_EX_NFORMATS-1. */
#define KT_EX_NFORMATS 3
const char *kt_exchange_format_id(int i);      /* "xml", "yaml", "litellm"; "" out of range */
const char *kt_exchange_format_label(int i);   /* "kiko XML", "kiko YAML", "LiteLLM config.yaml" */
const char *kt_exchange_default_name(int i);   /* "kiko-models.xml", "kiko-models.yaml", "config.yaml" */
int         kt_exchange_format_index(const char *id);   /* -1 when unknown */
/* A format preselected from a file name (path allowed): index, or -1 = no idea. */
int         kt_exchange_guess_format(const char *filename);

/* "/kiko/v1/import?format=yaml&dry_run=1[&allow_retarget=1][&prune=1]".  0, or -1 for an unknown format. */
int kt_exchange_import_path(char *buf, size_t sz, const char *fmt, int dry_run, int retarget, int prune);

/* The import report as text, one line per item, "\n" separated (malloc'd; NULL on OOM).
 * "Preview: 1 added, 2 changed, 3 unchanged, 0 not in the file", "+ name  ->  provider/model  [ROLES]  (added
 * disabled)", "~ name  changes: f1, f2", "= name", "- name  (...)", "! lost in this format: ...", "ERROR: ..." */
char *kt_exchange_render_diff(const struct cJSON *report);
/* Apply is offered after an error-free dry run that would add or change something (or delete, with prune). */
int   kt_exchange_can_apply(const struct cJSON *report, int prune);
/* GET /kiko/v1/doctor as text: a summary line, then the problems grouped by severity. */
char *kt_exchange_render_doctor(const struct cJSON *report);

#ifdef __cplusplus
}
#endif

#endif
