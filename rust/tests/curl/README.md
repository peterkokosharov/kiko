<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/tests/curl

Shell checks that start the mock upstream and a kernel app, then use `curl`. One script per step: `s01.sh`-`s14.sh`
(no s08); `sNN_app.py` is the small Python app a script starts (s03, s05, s07, s10, s11, s12). `lib.sh` (kit) gives
`start_mock`, `start_py`, `expect_eq`; it kills everything it started on exit and uses loopback only.
`s14.sh` checks the service files (`systemd-analyze verify`, `sh -n`, plist keys) and then runs `../budget.sh` (budgets); the measures are recorded in `../../docs/SIZE.md`.

Run from `rust/` after `cargo build --release` (not verified here): `bash tests/curl/s03.sh`. Green = exit 0, no
"CURL CHECK FAIL". Red = the message names the script and the failed check; run the same step's py test too.
State: [STATUS.md](STATUS.md).
