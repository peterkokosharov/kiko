<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/tests/py

Python unittest files that drive the built kernel through `python/kikokernel` (standard library only).
`test_sNN_<topic>.py` = backlog step NN: s01 ABI, s02 events, s03 server, s04 limits, s05 stream, s06 SSE,
s07 client, s09 pool, s10 retry, s11 tokens, s12 WebSocket, s15 client fixes, s16 server fixes, s17 gateway,
s18 POST retry. There is no s08. `kktest.py` is the shared helper (library path, `Mock`, `KEY`); it puts `python/`
first on `sys.path` and is kit-hashed: do not change it.

Run from `rust/` (not verified: needs the built library): `python3 -m unittest discover -s tests/py -t tests/py`.
Green = 52 tests OK. Red = open the failing step file; a missing library gives a clear error from `kktest.lib_path()`.
State: [STATUS.md](STATUS.md).
