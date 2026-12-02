# Tray "Models" panel: make it editable (owner, 2026-11-27)

Today the Models panel in every tray (native Win32 / GTK3 / TQt / Qt6, and the tk tray) is a read-only table:
Name, Roles, Enabled, Status, Context, Max out.

Owner's requests:
1. **Roles**: instead of a static text field, a **multi-select list box** with the role classes (OPUS, SONNET, HAIKU,
   CODER, EYES, ...). The primary role is marked (e.g. first / bold); at least one role must stay selected.
2. **Enabled**: a **checkbox** per model, so a model can be enabled / disabled by hand from the tray.
3. A **"Save changes"** button: nothing is written until it is pressed; Cancel/close without saving keeps the DB
   unchanged; a short confirmation line after save ("2 models changed").

Implementation notes (for the design step):
- Write through the existing management API with the tray's management token, not by opening the SQLite file:
  `POST /kiko/v1/models/{name}/roles` exists (v10); enable/disable needs an endpoint if missing
  (or reuse the CLI semantics: enable-model / disable-model).
- Enabling a model should run one ping first and refuse (with the reason) if it does not answer.
- One shared presenter in tray/common (kt_presenter.c) drives all native trays; each view only renders the
  check box and the multi-select list; the tk tray follows the same model.
- Tests: presenter tests for dirty state, save, cancel, "at least one role", ping refusal; ctest for each toolkit
  where it builds.

Sources: owner's message in the roni session, 2026-11-27.
