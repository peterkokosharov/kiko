# kikolib changes

## 0.3.0 - yaml_lite leaves kikolib

`yaml_lite` is removed from kikolib (a YAML reader does not belong in the shared base). kiko-lite keeps the
code as its own private module `kiko_lite/yaml_lite.py` (needed by `kiko import` of an old kiko.yaml and by
the models/keys exchange reader). Breaking for any consumer that does `from kikolib import yaml_lite`: it must
carry its own copy (rex does: config.py, sources.py, orchestrator/policy.py). No other module changed.
Considered and kept after checking consumers: websocket (used by spy), winhttp (Windows default; switch
`KIKO_HTTP_IMPL=stdlib`), dcop keystore backend (TDE), tomlwrite, server watchdog / RSS limit / drain.

## 0.2.1 - lingering close reads up to 1 MiB

`server.LINGER_BYTES` 64 KiB -> 1 MiB. A request rejected early (403/415/411) with a body larger than the cap
was closed with unread data, and on macOS (smaller loopback buffers) that RST destroyed the answer before the
client read it. The close is still bounded in time (1 s) and runs per connection thread.

## 0.2.0 - first pinned release

First release meant to be copied unmodified into other projects (see README, "How other projects take
kikolib"). Ships `SHA256SUMS`. Version 0.1.0 was an unreleased stamp and is ambiguous; do not use it.

Modules: config, dotenv, factory, http, keystore, logs, posix, retry, server, sse, tokens, tomlwrite,
websocket, winhttp, yaml_lite.
