<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# docs/gateway/site

Site pages in English (en/) and Bulgarian (bg/): README, ARCHITECTURE, CODE-TOUR, MODEL-CLASSES, NUMBERS,
ROADMAP. html/ is generated, never edit by hand.

Build (stdlib only, from the repo root): `python -I docs/gateway/site/build_site.py`
It reads `<lang>/*.md` and writes html/<lang>/*.html plus html/index.html (redirect). Do not put other .md files
(such as STATUS.md) into en/ or bg/: every .md there becomes a page. Their state is in ./STATUS.md.

Green: the script prints the written files and index.html target without a traceback. Red: fix the Markdown
named in the error and re-run. Not run in this check.
