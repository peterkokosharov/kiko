<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# docs

User, install, design and test documentation for kiko. Plain Markdown; nothing here is built or run.

## Sub-folders
- [clients/](clients/README.md) - how to point CLI clients (Codex, Aider, Goose, Gemini, OpenCode) at kiko.
- [design/](design/) - dated design notes (backends, models exchange, runtime lib, session auth).
- [gateway/](gateway/README.md) - kiko-lite docs: Linux install, deploy, home test, site pages, kikolib guide.
- [macos/](macos/README.md) - launchd plist template.
- [proposals/](proposals/README.md), [research/](research/README.md) - proposals and research notes.
- [schema/](schema/README.md) - XSD of the models exchange file.
- [tray/](tray/README.md) - tray docs and screenshots.

## Root files (24)
- Install: INSTALL.md, INSTALL-LINUX-DETAILS.md, install-mint.md, WINDOWS-PORTABLE-INSTALL.md, CLAUDE-CHAIN-WINDOWS.md.
- Use: KIKO-AND-CLI.md (+ .bg.md), MODELS.md, WINDOWS-FREE-MODELS.md, openrouter-local-proxy.md, API-CONTRACT.md.
- Build and publish: BUILD.md, BUILD-MATRIX.md, GUI-LAYER.md, PUBLISHING-KIKO-LITE.md, PUBLISHING-KIKOLIB.md.
- Test plans: TEST-PLAN-MACOS.md, TEST-PLAN-MINT.md, TEST-PLAN-PLASMA.md, TEST-PLAN-WINDOWS.md.
- Other: STDLIB-2.md, REVIEW-NOTES.md (2026-11-24 snapshot), kikolib-review-beam.md, STATUS.md.
- CI: CI-WORKFLOWS.md (what each GitHub workflow does; sidecar, because `.github/` is a kit path) and CI-WORKFLOWS.STATUS.md.

## How to use
Start with INSTALL.md. Docs name commands and paths of other folders; if a command fails, check STATUS.md
(known stale docs are listed there) before trusting the text.

Green: links resolve and commands match the code. Red: a stale path or name; fix the doc, not the code.
