<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# reviews

Reviewer (Opus) verdicts per step: `SNN-ACCEPT.md` / `SNN-REJECT.md`, and deep-review reports. Written by the
reviewer only, in "KIT:" commits tagged `kiko-kit-<sha12>` (a kit path: the implementer never writes here). Every
ACCEPT cites the CI run of `.github/workflows/kernel-gates.yml` (URL + commit sha; every run successful: for the
`SNN: tests` commit that means the trusted gate was RED, for the `SNN: code` commit GREEN) and the output line of
`check_kit.py --reviewer KIT_BASE`. A REJECT lists findings with ids (`F1`, `F2`, ...): each `SNN: review fix`
commit must name one of them (check_kit.py checks it). Logs under `run/` are never cited as evidence.
