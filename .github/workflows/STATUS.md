<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# STATUS - .github/workflows

Purpose: CI for tests, tray builds, PyPI publishing and the rust-lib gates.

State: partial
Evidence: 5 workflow files read (triggers and steps); paths in them checked to exist (tools/run_tests.py,
gateway/tools/kikolib_manifest.py, tray/win, tray/common, rust/lib-kit, the two gateway tests).

What works: not verified. No workflow was run in this check; run history is on GitHub, not here.

Missing / known gaps:
- kernel-gates.yml comments mention `kernel.yml` (S12, macOS/BSD rows); no such file exists in the repo.
- tests.yml and win-tray.yml use unpinned actions (@v4/@v5); the two PyPI workflows pin full SHAs.

Next steps:
1. Decide whether kernel.yml is still planned; fix the comment if not.

Last checked: 2026-12-12
