<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/container (sidecar README)

Sidecar: `rust/container/` is hash-checked (`lib-kit/KIT.sha256`, `lib-kit/tools/check_kit.py`), so no file may be
added inside it. State: see the section "rust/container" in [STATUS.md](STATUS.md).

The agent-team ("convict") kit for building the kernel with models in a container on a Linux box with Podman/Docker:

| File | What |
|---|---|
| `Dockerfile` | image `kiko-rs-convict`: Rust stable, libcurl, Python 3, curl, binutils, systemd-analyze, tinyproxy, OpenCode |
| `run.sh` | the driver (plain bash): per step coder -> gate -> secret check -> reviewer -> Opus verdict -> ACCEPT/REJECT |
| `stop.sh` | kill switch (`--revoke` also locks the secrets file) |
| `convict-gate` | mechanical gate inside the image; last line `GATE: GREEN` or `GATE: RED` |
| `convict-step` | one agent turn inside the container (`coder` or `reviewer`) |
| `opus-check.sh` | host-side judge via `claude -p`; prints ACCEPT / REJECT / ERROR |
| `allowlist.txt`, `team.env`, `opencode.json` | egress allow-list regexes, model ids (`CHANGE-ME` blocks `run.sh`), OpenCode config |

Run: follow `docs/HOME-RUN.md` step by step (build the image from `container/`, then `container/run.sh --only S01`).
NOT TESTED: written without a container engine; not run on this machine. Green = `GATE: GREEN` and an ACCEPT line
per step; red = read `~/exp/kiko-rs/results/latest/` and HOME-RUN.md, stop at the first failing step and fix the kit
through a reviewer "KIT:" commit.
