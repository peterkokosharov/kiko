<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# STATUS - rust/tests/curl

Purpose: curl-level checks per step.
State: partial. 20 files: `lib.sh`, 13 scripts s01-s14 (no s08), 6 app files. Not run in this check (needs cargo, Unix).
Open items: s07, s09-s12 and s14 have no header comment; s13 only checks that no key leaks.
Last checked: 2026-12-12
