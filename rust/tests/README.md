<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/tests

Acceptance tests of the kernel. Everything needs a built `libkiko_kernel` (`cargo build --release`, output
`target/release/libkiko_kernel.so`, or set `KIKO_KERNEL_LIB`), a Unix box and Python 3.11+; none of it was run on
this Windows machine (not verified).

| Path | What |
|---|---|
| `py/` | 15 unittest files, 52 test functions, steps S01-S12 and S15-S18; helper `kktest.py` |
| `curl/` | `s01.sh`-`s14.sh` (no s08) curl checks plus small Python apps; `lib.sh` helpers |
| `gates/` | `g01.sh`-`g12.sh`, gates of the lib-kit steps (RED by design until built) |
| `golden/` | JSON vectors made from kikolib (retry, SSE, tokens) and test-only TLS files; see `golden.README.md` |
| `lib/check.sh` | the only way a gate prints "OK" (kit); see `lib.README.md` |
| `mock_upstream.py` | OpenAI-style mock upstream (stdlib; prints `mock listening on 127.0.0.1:<port>`) |
| `budget.sh` | size/RSS/threads/fd budget measure (S14) |

Run from `rust/`: `python3 -m unittest discover -s tests/py -t tests/py`. Green = every test passes. Red = read the
failing `test_sNN_*.py` header and `docs/WORKLOG.md` for that step; if every test errors on load, the library path
is wrong or the .so is not built. Port clash: the mock and apps pick a free port. State: [STATUS.md](STATUS.md).
