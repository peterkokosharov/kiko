<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# web/static

The two static assets of the web admin UI, served by `web/ui.py`: `live.js` (26 lines, live request log via EventSource,
inserts text with `textContent` only) and `style.css` (41 lines). The CSP of the pages allows only these (`script-src 'self'`).
Nothing to build. Check: `python -m web`, open http://127.0.0.1:4001/, log in, open Logs; the live view fills in when
requests pass the proxy. Tests that serve them: `gateway/tests/kiko/test_web_ui.py` (see `../README.md`). State: [STATUS.md](STATUS.md).
