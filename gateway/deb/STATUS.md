# STATUS - gateway/deb

Purpose: skeleton of the 0.2.0 Debian package of the LiteLLM-based kiko.

State: dead
Evidence:
- `git log -1 -- gateway/deb` = 6f0290e 2026-11-09 "chore: initial monorepo" (never touched since)
- 6 tracked files: `build_deb.sh`, `kiko_0.2.0_amd64/DEBIAN/{control,conffiles,postinst}`, two `.gitkeep`

What works:
- Nothing. `build_deb.sh:7-9` copies `../kiko.service` and `../releases/kiko-0.2.0-py3-none-any.whl`
  (`gateway/releases/` does not exist); not run (would write into the repo).

Missing / known gaps:
- `DEBIAN/control:2-8` Version 0.2.0, `Depends: python3.12, python3-pip`, "backed by LiteLLM".
- Header of `build_deb.sh:4` is an `# LLM:` line (not the `AI models:` rule).
- No file refers to this folder outside docs/tests (git grep); `packaging/build-deb.sh` is the live .deb builder
  (version 0.3.0, `Architecture: all`, `Depends: python3 (>= 3.10), libsecret-tools, curl`).

Docs accuracy: no README here; nothing documents that it is obsolete.

Duplicates / overlaps: fully replaced by `packaging/build-deb.sh`.

Next steps:
1. Delete the folder (after the check in gateway/STATUS.md next step 1).

Audited: 2026-12-06, read-only; evidence = file:line / git log
