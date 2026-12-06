# STATUS - rust/docs

Purpose: plan, rules, run protocol and logs of the kernel project (PLAN, PLAN-LIB, RULES, SIZE, WORKLOG,
AUDIT-STATUS, HOME-RUN, READING-GUIDE). PLAN*.md and RULES.md are single kit-hashed files: edit them only in a
kit-aware commit.

State: partial, partly stale
Evidence: `git log -1 -- rust/docs` = 262ba6f 2026-12-05 (kit commit). `WORKLOG.md` ends at S13 then S00.

What works: WORKLOG S01-S13 and SIZE.md (S14) are consistent with the code layout. AUDIT-STATUS is checked by
`lib-kit/tools/check_audit.py` (47 rows: 12 fixed, 11 open, 22 owner, 3 kit, counted from the table).

Missing / known gaps:
- WORKLOG has no lines for S14-S18, although `SIZE.md` (S14) and tests `test_s15..s18` exist.
- `PLAN.md:7` "Status: plan + ready kit, no code yet" is wrong; PLAN shows `src/client/` (folder), code has files.
- SIZE.md limits differ from the plan budgets (`PLAN.md:137-139`).

Docs accuracy: partly stale (status text). Rules and kit descriptions are current to kit round 4.

Duplicates / overlaps: `READING-GUIDE.md` and PLAN section 4 both describe the source layout.

Next steps:
1. Fix the status lines (AUDIT row M10, owner item) and add S14-S18 to WORKLOG.

Audited: 2026-12-06, read-only; evidence = file:line / git log
