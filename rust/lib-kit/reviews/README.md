<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# reviews

Reviewer (Opus) verdicts per step: `SNN-ACCEPT.md` / `SNN-REJECT.md`, and deep-review reports. Written by the
reviewer only, in "KIT:" commits (a kit path: the implementer never writes here). Every ACCEPT cites the CI run
of `.github/workflows/kernel-gates.yml` (URL + commit sha) for the `SNN: tests` commit (RED) and the `SNN: code`
commit (GREEN), and the output line of `check_kit.py --reviewer KIT_BASE` (KIT_BASE itself stays in the
reviewer's own notes, not here). Logs under `run/` are never cited as evidence.
