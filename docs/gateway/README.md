<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# docs/gateway

Documentation for the kiko-lite gateway (code in gateway/). Markdown only; nothing runs from here.

- KIKO-LITE-README.md, KIKO-LITE-LICENSE - the README and license shipped inside the kiko-lite package.
- LINUX-INSTALL.md, LINUX-KEYSTORE-TEST.md - Linux install and key-store check
  (script: gateway/tools/linux_keystore_check.py).
- GITHUB-DEPLOY.md (+ .bg.md), HOME-TEST.md (+ .bg.md) - deploy via GitHub and the home test.
- Q4OS-TRAY-PLAN.md - plan for a Q4OS tray applet (experimental, partly historical).
- [kikolib/](kikolib/) - kikolib user guide (md, html, pdf).
- [site/](site/) - EN/BG site pages and build_site.py.

Check the kikolib guide: `python -I tools/kikolib_guide.py check` (expect rc 0). Other files have no checks.
If red: regenerate with the same tool. See STATUS.md for stale docs.
