# STATUS - docs/tray

Purpose: GTK3 tray user guide (USER-GUIDE-GTK3.html) and screenshots of the Windows tray dialogs.

State: partial
Evidence:
- USER-GUIDE-GTK3.html; screenshots/: add-model, delete-model, edit-model, edit-models, exchange-doctor, exchange-export, exchange-import (png).

What works:
- Screenshots match the dialogs present in tray/win (win_edit.c, win_model.c, win_exchange.c, win_delete.c); images not opened.

Missing / known gaps:
- The guide is for GTK3 while the screenshots show the Windows tray; tray/gtk3/README.md (0.4.0) says the GTK3 tray is supported, with the newer windows not yet walked through by hand.
- No guide for qt6, mac, tqt3 (they have no Edit models implementation that compiled).

Docs accuracy: partly stale
- Guide describes Edit models / Exchange on GTK3; code was ported from Windows (56ee529) but never confirmed running.
- Overlaps docs/TRAY-USER-GUIDE.md (302 lines).

Duplicates / overlaps: docs/TRAY-USER-GUIDE.md.

Next steps:
1. Say in the guide which tray the screenshots come from.
2. Merge with TRAY-USER-GUIDE.md or cross-link.

Audited: 2026-12-06, read-only; evidence = file:line / git log
