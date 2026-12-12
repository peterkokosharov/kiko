# STATUS - docs/macos

Purpose: launchd plist template for running kiko-lite as a user agent on macOS.

State: partial
Evidence:
- com.kiko.lite.plist: placeholders `/ABSOLUTE/PATH/TO/kiko-lite` (:14), `REPLACE_WITH_HOME` (:21-22).

What works:
- Template is syntactically a plist; never loaded on a Mac (tray/mac is experimental, never compiled). Not verified.

Missing / known gaps:
- No install step in tools; the tray is said to load it (:6) but the mac tray never compiled.
- Not covered by TEST-PLAN-MACOS.md checks (21 lines).

Docs accuracy: unknown
- Service launch command not compared with gateway/tools/kiko-lite.service (ExecStart).

Duplicates / overlaps: gateway/tools/kiko-lite.service, rust/service/*.

Next steps:
1. Test on a Mac, or mark as untested in the file header.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added, file lists re-counted; other claims not re-verified)
