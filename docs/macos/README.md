<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# docs/macos

com.kiko.lite.plist - launchd user-agent template for kiko-lite on macOS.

Use: copy to ~/Library/LaunchAgents/, replace `/ABSOLUTE/PATH/TO/kiko-lite` and `REPLACE_WITH_HOME`, then
`launchctl load` it. Check syntax: `plutil -lint com.kiko.lite.plist` (macOS only).
Never loaded on a real Mac so far; see STATUS.md and ../TEST-PLAN-MACOS.md.
