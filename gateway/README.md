<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# gateway

The kiko gateway: a stdlib-only Python server that speaks the Anthropic `/v1/messages` API (plus OpenAI chat/responses
and Gemini fronts) and routes to OpenAI-compatible upstreams with failover. Python 3.12+, no third-party runtime deps.

| Folder / file | What | Docs |
|---|---|---|
| `kiko_lite/` | the gateway itself (routes, providers, SQLite, management API, CLI) | `kiko_lite.README.md` |
| `kiko_runtime_lib/` | library to assemble a kiko (Config, Server, Gateway) | `README.md` inside |
| `kikolib/` | small primitives (config, http, keystore, ...); hash-checked, do not edit | `README.md` inside |
| `tools/` | build/install/check tools (wheel, zip, systemd unit) | `tools/README.md` |
| `kiko-lite-dist/` | PyPI packaging files for `kiko-lite` | `kiko-lite-dist/README.md` |
| `examples/` | smallest program on `kiko_runtime_lib` | `examples/README.md` |
| `demos/kikolib/` | runnable kikolib demos | `README.md` inside |
| `tests/` | tests (`tests/kiko/` is kit-frozen) | `tests.README.md` |
| `kiko-config.yaml`, `kiko-sample.yaml` | old-format YAML samples used by tests and `kiko import` | `STATUS.md` |

Run: `python -m kiko_lite` (repo root and `gateway/` on `PYTHONPATH`). Test: see `tests.README.md`.
`dist/` is git-ignored build output. Each folder has a STATUS file (a sidecar `<folder>.STATUS.md` where the folder is
frozen or hash-checked).
