# STATUS - docs/proposals

Purpose: proposals (doctor maintenance services, editable tray models panel, static-analysis review notes).

State: stale
Evidence:
- Four files, 2026-11-26 / 27; the tray proposal is built in the native Windows and GTK3 trays (tray/win/win_edit.c).

What works:
- 2026-11-27-tray-models-panel-edit.md: implemented in win/ and gtk3/ (Edit models window); qt6/mac/tqt3 "not compiled yet".
- nosonar-review.md / nosonar-verdict.md: review notes; line refs not re-checked (code has moved).

Missing / known gaps:
- 2026-11-26-doctor-services.md ("draft"): doctor in gateway/kiko_lite/doctor.py is diagnosis plus key hints; the
  proposed maintenance actions were not found. Treat as not built.
- 2026-11-27-tray-models-panel-edit.md:23 contains a private reference; remove before publishing.
- nosonar-verdict.md:1 names an AI model as author of the review; rephrase as "independent review".

Docs accuracy: partly stale
- Tray proposal still reads "today the panel is read-only" (line 2); false for win/ and gtk3/.
- Doctor proposal assumes schema v10; current schema is v13 (CHANGELOG.md "backends ... schema v13").

Duplicates / overlaps: none found.

Next steps:
1. Remove the private reference at line 23 before the next push.
2. Mark the tray proposal "implemented (win, gtk3)"; mark the doctor proposal "not built".
3. Either move the NOSONAR pair to an archive or add a date and outcome line.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added, file lists re-counted; other claims not re-verified)
