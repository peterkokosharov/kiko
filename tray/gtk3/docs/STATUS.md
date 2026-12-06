# STATUS - tray/gtk3/docs

Purpose: technical notes for the GTK3 view (`GTK3-TRAY.md`, 417 lines).

State: stale
Evidence:
- `git log -1 -- tray/gtk3/docs` = 9dd9736 2026-11-24. The code gained Edit models, Add/Edit and Export/Import on
  2026-12-05 (56ee529). `grep -ci "edit models|exchange|add model" GTK3-TRAY.md` = 0.

What works:
- Describes menu, dialogs, XApp fallback, notify-send, seahorse and the flock lock; these match `gtk_view.c`.

Missing / known gaps:
- Nothing about gtk_edit.c, gtk_model.c, gtk_exchange.c (about 1.7k of the 2.2k GTK lines).
- The user guide `docs/tray/USER-GUIDE-GTK3.html` (2026-12-05) is newer and covers them.

Docs accuracy: partly stale
- Header says "XFCE, GNOME"; README says GNOME Shell shows no icon without an extension.

Duplicates / overlaps: overlaps gtk3/README.md, docs/GUI-LAYER.md and the HTML user guide.

Next steps:
1. Add sections for the three windows, or fold the file into README and delete it.

Audited: 2026-12-06, read-only; evidence = file:line / git log
