<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/tests/golden (sidecar README)

Sidecar: `rust/tests/golden/` is hash-checked (kit); no file may be added inside it.

Frozen test vectors, made by `tools/make_golden.py` from the real kikolib:
`retry_after.json`, `retry_rules.json` (retry policy), `sse_encode.json`, `sse_parse.json` (SSE), `tokens.json` (token
estimate), `baseline-counts.json` (minimum passed tests per base-gate suite, read by `check_rules.py --counts`).
`tls/` holds test-only certificates for loopback tests (its own README explains them; the private key there is
public test material, never use it elsewhere). Consumers: the Rust unit tests and `tests/py`. Do not edit by hand;
a mismatch means the kernel differs from kikolib: fix the kernel or record the difference in `docs/COMPAT.md`.
State: [golden.STATUS.md](golden.STATUS.md).
