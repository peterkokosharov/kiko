<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# kiko-rs (kiko-kernel)

The Rust system core of the kiko gateway: one shared library (`libkiko_kernel.so` on Linux/FreeBSD,
`libkiko_kernel.dylib` on macOS) with a small C ABI. It does the hot path - HTTP server, upstream HTTP client
(system libcurl), SSE, retry, WebSocket, token estimate. A Python app (standard library only) keeps the
configuration and the gateway logic and drives the library through `ctypes`. Runs as a service (systemd, FreeBSD
rc.d, launchd). Unix only; no Windows, no UI.

**Status: experimental.** Steps S01-S13 of the plan are built and were gated on a home Linux box (about 3,800 lines
of Rust in `src/`, a C ABI, a prototype Python binding in `python/kikokernel/`); the size measures (S14) and later
fixes are recorded in `docs/`. Nothing in the kiko gateway uses it yet, it is not part of any package or of
`tools/run_tests.py`, and `Cargo.toml` is 0.1.0. The lib-kit round (kikolib on the kernel) has not started.
Everything was written by agents. See:

- [docs/PLAN.md](docs/PLAN.md) - goal, kikolib inventory (port vs stay), architecture, dependencies, C ABI, Python
  API, tests, budgets, backlog S01-S14, platforms, install layout, run protocol, go/no-go, decisions
- [include/kiko_kernel.h](include/kiko_kernel.h) - the C ABI contract
- [lib-kit/HANDOFF.md](lib-kit/HANDOFF.md) - the next work: kikolib on the kernel (steps S01-S12,
  rules N1-N18, budgets, gates; plan [docs/PLAN-LIB.md](docs/PLAN-LIB.md)); rexlib phase: see rex/rust/ in the rex repo
- [docs/RULES.md](docs/RULES.md) - the rules every agent reads
- [docs/HOME-RUN.md](docs/HOME-RUN.md) - the owner's numbered steps (build image, run, watch, stop, collect, merge)
- [docs/READING-GUIDE.md](docs/READING-GUIDE.md) - the order to read the code in
- `container/` - Dockerfile, driver `run.sh`, gate `convict-gate`, judge `opus-check.sh`, kill switch `stop.sh`
- `service/` - systemd unit, FreeBSD rc.d script, launchd plist, sample `kernel.toml`
- `tests/` - mock upstream, golden files from kikolib, 52 Python tests (S01-S12, S15-S18), curl checks, step gates

Hash-checked kit folders (`container/`, `service/`, `tools/`, `lib-kit/`, `tests/golden/`, `tests/lib/`) get no README or
STATUS inside them; their sidecars sit next to them: `container.README.md`, `service.README.md`, `tools.README.md`,
`lib-kit.STATUS.md`, `lib-kit-tools.README.md`, `tests/golden.*.md`, `tests/lib.*.md`.

This folder is `rust/` of the kiko repository; nothing in it depends on where it lives.

## License

MIT, see [LICENSE](LICENSE).
