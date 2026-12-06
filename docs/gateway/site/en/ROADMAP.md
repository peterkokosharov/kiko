# Roadmap

Everything on this page is **planned** unless it says otherwise.

## Watchdog and failover inside a class (DONE, task #90)

Implemented: `HealthProber` (background thread, `health_check_interval` setting) probes enabled models and writes
`models.status` (ok/error) via `status_hook`. The resolver's `best()` prefers ok over unknown, and `candidates()`
returns all models of a class sorted by status (ok, unknown, error) for failover. The retry layer retries the
same upstream on 429/5xx/connect errors; failover to the next candidate happens in the gateway. Verified by
75 tests in `test_kiko_lite_failover.py`.

Honest history: the older LiteLLM-based kiko-full had a background health loop (`_health_loop`). kiko-lite does
not have one yet. The `models.status` and `last_check` columns exist (copied from kiko-full) but nothing in kiko-lite
writes them automatically.

Plan: a watchdog thread probes each enabled model, writes `status` (`ok` / `down`), and the resolver already prefers
`ok` over `unknown`. Failover then means: if the best model is `down`, the next candidate of the same class by
`priority` is used.

```mermaid
flowchart LR
    W["Watchdog (planned)"] -->|"probe"| P["Provider models"]
    P -->|"ok / error"| W
    W -->|"write status"| DB[("models.status")]
    R["Resolver"] -->|"best(class)"| DB
    R --> CH["Next alive candidate of the class"]
```

## Updatable providers (planned, task #91)

Providers should be updatable without reinstalling the program: one or 100 at once, reloaded without a reinstall.
Each provider module will record the LiteLLM commit it was ported from, so we know what upstream fixes we have and
what we do not. Today the provider table is a Python dict in `kiko_lite/providers/__init__.py`, the quirks are
data in `kiko_lite/providers/quirks.py` and the one (OpenAI-format) translator is a normal module; no reload
mechanism exists.

## The event-driven fix procedure (planned)

LiteLLM is the world's collective experience with provider quirks. kiko-lite does not copy it; it ports small fixes
when a model breaks.

```mermaid
flowchart TD
    A["A model breaks"] --> B["Watchdog sees it"]
    B --> C["Mark model down, fail over inside the class"]
    C --> D["Wait for a LiteLLM fix"]
    D --> E["Port the small change to the provider module"]
    E --> F["Test"]
    F --> G["Review (a stronger model)"]
    G --> H["Bundle the provider update"]
    H --> I["Deploy: reload, no reinstall"]
    I --> J["Watchdog confirms the model is alive"]
```

## Router target (planned)

A cheap home router can run kiko-lite as an always-on service.

| Item | Value |
|---|---|
| System | OpenWrt |
| Python | python3 3.12, 3.13 or 3.14 (kiko-lite needs 3.12+) |
| Space | 128 MB or more flash, 256 MB or more RAM, or a USB stick |
| Service | `procd` init script |
| Keys | env or `.env` next to the DB (no desktop key store on a router) |

Not verified: the exact OpenWrt package set, the memory of kiko-lite on the router architecture, and whether the
standard-library modules kiko-lite imports (`sqlite3`, `ssl`, `ctypes`) are all present in the OpenWrt python
packages. These need a test on a real device.

## Linux targets

Linux Mint 22.3 and Q4OS 6 (TDE). The Linux key stores (secret-tool, KWallet, dcop for TDE) are in
`kikolib/keystore.py`; `dcop` is marked unverified in `kikolib/README.md`, and `tools/linux_keystore_check.py` and
`docs/LINUX-KEYSTORE-TEST.md` exist for checking them on a real machine.
