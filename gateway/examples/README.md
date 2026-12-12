<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# gateway/examples

`assemble_kiko.py`: a whole kiko in a few lines (`Server(Config.from_args()).serve_forever()`).

Run (repo root and `gateway/` on `PYTHONPATH`): `python gateway/examples/assemble_kiko.py --help`.
Green = the server starts and prints a listening line, `GET /health` answers, Ctrl+C exits 0.
Red: a `kiko: <message>` exit means a bad setting (see `kiko_runtime_lib/README.md`).
Not run in this pass; the same API is exercised by `tests/kiko/test_lib_kiko_e2e.py`.
