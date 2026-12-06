# STATUS - docs/gateway (root files)

Purpose: gateway documentation: dev notes, Linux install, deploy, home test, keystore test, Q4OS plan, strip manifest.

State: stale
Evidence:
- DEV.md:5 "kiko is a security-hardened LiteLLM proxy"; the live gateway is stdlib-only kiko_lite (gateway/kiko_lite).
- Last real change to site/dev docs: d5ac758 2026-11-28.

What works:
- KIKO-LITE-README.md, KIKO-LITE-LICENSE: describe kiko-lite correctly (LICENSE credit to the ported upstream is intentional).
- GITHUB-DEPLOY.md, HOME-TEST.md (+ .bg): no LiteLLM terms; not run.

Missing / known gaps:
- No document marks which files describe the old fork.

Docs accuracy: wrong for LiteLLM-era files, partly stale for the rest
- DEV.md: wrong. LiteLLM route code, `litellm/proxy/auth/user_api_key_auth.py` (:34), `kiko_sqlite_logger.py`
  (:145), `litellm_params` (:80, :220), FastAPI. None of these exist in the tree (11 LiteLLM hits).
- STRIP-MANIFEST.md: describes stripping the fork (35 LiteLLM hits); history, not current.
- Q4OS-TRAY-PLAN.md: partly stale; backends "kiko-lite, kiko-full, litellm" (:100), routes taken from
  `litellm/proxy/kiko_server.py` (:88). kiko-full is gone.
- LINUX-INSTALL.md: partly stale (links to moved docs, see docs/STATUS.md).
- LINUX-KEYSTORE-TEST.md: refers to the check script; script lives at gateway/tools/linux_keystore_check.py.
- GITHUB-DEPLOY / HOME-TEST bg copies: same length as en for HOME-TEST (231 vs 233); not diffed.

Duplicates / overlaps: Linux install overlaps docs/INSTALL-LINUX-DETAILS.md and docs/install-mint.md.

Next steps:
1. Move DEV.md, dev/index.html, STRIP-MANIFEST.md to an "archive-litellm-era" note or label them at the top.
2. Rewrite DEV.md from gateway/kiko_lite (app.py routes, db.py, resolver.py) if a dev guide is wanted.
3. Fix the moved links in LINUX-INSTALL.md.

Audited: 2026-12-06, read-only; evidence = file:line / git log
