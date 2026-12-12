# STATUS - docs/gateway (root files)

Purpose: gateway documentation: dev notes, Linux install, deploy, home test, keystore test, Q4OS plan, strip manifest.

State: partial (the LiteLLM-era files were removed in 0.4.0; the rest is current or marked)
Evidence:
- `DEV.md`, `dev/`, `diagrams/`, `STRIP-MANIFEST.md` and `kikolib/INVENTORY.md` (LiteLLM-fork layout) were removed.

What works:
- KIKO-LITE-README.md, KIKO-LITE-LICENSE: describe kiko-lite correctly (LICENSE credit to the ported upstream is intentional).
  Python floor 3.12 since 0.4.0 (also in LINUX-INSTALL.md, LINUX-KEYSTORE-TEST.md and the site pages).
- GITHUB-DEPLOY.md, HOME-TEST.md (+ .bg): no LiteLLM terms; not run. HOME-TEST records version 0.3.0 as tested.

Missing / known gaps:
- Q4OS-TRAY-PLAN.md still names "kiko-full" in its routes and backend list; a note at the top marks those passages
  historical and the TQt3 applet experimental.
- LINUX-INSTALL.md: partly stale (links to moved docs, see docs/STATUS.md).
- LINUX-KEYSTORE-TEST.md: the check script lives at gateway/tools/linux_keystore_check.py.
- GITHUB-DEPLOY / HOME-TEST bg copies: not diffed against en.

Docs accuracy: partly stale (Q4OS plan, LINUX-INSTALL links)

Duplicates / overlaps: Linux install overlaps docs/INSTALL-LINUX-DETAILS.md and docs/install-mint.md.

Next steps:
1. Fix the moved links in LINUX-INSTALL.md.
2. Write a short developer guide from gateway/kiko_lite (app.py routes, db.py, resolver.py) if one is wanted.

Audited: 2026-12-06 (refreshed after the 0.4.0 clean-up); evidence = file:line / git log

Last checked: 2026-12-12 (README added, file lists re-counted; other claims not re-verified)
