# STATUS - tray/mac

Purpose: Cocoa (Objective-C, ARC) view of kiko-tray: NSStatusItem, NSMenu, launchctl control of a user LaunchAgent.

State: experimental (written without a Mac, never built)
Evidence:
- `git log -1 -- tray/mac` = 4c579f5 2026-11-28 "Edit models window ... not compiled yet". 4 .m files, 836 lines
  plus Info.plist.in.
- `tray/CMakeLists.txt:105` "UNVERIFIED: written without a Mac". No macOS CI job.

What works:
- Nothing verified. Start/stop through launchctl for com.kiko.lite (`mac_host.m:5-6, :43`); the sample plist is
  `docs/macos/com.kiko.lite.plist`.

Missing / known gaps:
- No Export / Import and no Add/Edit/Delete model: `mac_view.m:329` sets only `show_models_edit`.
- README.md (added in 0.4.0) says "experimental"; no tests; no login-item autostart.

Docs accuracy: accurate where it speaks
- `docs/TEST-PLAN-MACOS.md` and BUILD-MATRIX say "unverified", which is true.

Duplicates / overlaps: none (the only macOS port).

Next steps:
1. Build on a Mac with `tray/tools/build-macos.sh`; add a CI job or mark the folder experimental.

Audited: 2026-12-06, read-only; evidence = file:line / git log
