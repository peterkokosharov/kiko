# kikolib changes

## 0.3.2 - neutral secret-tool attribute

`keystore.SecretToolStore` (GNOME Keyring / KDE via libsecret) now writes secrets under the attribute
`kikolib <NAME>`. Reads try `kikolib` first and then the legacy attribute used up to 0.3.1, so secrets
stored by older versions keep working without any action; `delete` clears both. A lookup that times out is
not repeated on the legacy attribute (no second unlock wait). To move an old secret to the new attribute,
read it and store it again (`keystore.set_secret`), then remove the legacy entry; the user guide shows the
`secret-tool` commands. Other stores (Windows Credential Manager, Keychain, KWallet, DCOP) are unchanged.

Documentation: README wording made neutral; references to private projects removed.

## 0.3.1 - code-smell cleanup, no behaviour change

SonarQube findings fixed without changing behaviour or API: `logger.exception` instead of
`logger.error(..., exc_info=True)`; duplicated literals in `server` and `config` became module constants;
redundant exception classes dropped (`binascii.Error`, `BlockingIOError` were already caught as their
parents); unused `cur` in `tomlwrite._apply` and the unused `method` argument of the private `http._wrap`
removed; `sse` merges a nested `if`. Deliberate patterns (catching `BaseException` to release a connection
before raising a mapped error, interface signatures with unused arguments) carry a `NOSONAR` reason.

Packaging (no code change): the folder also carries `pyproject.toml` (hatchling, build-time only),
`README-PYPI.md` and `LICENSE`, so `pip install kikolib` from PyPI is possible; the wheel ships only the
modules, `README.md` and `CHANGES.md`. Copy-the-folder consumers are unaffected (re-run the manifest check
after re-copying). Publishing: `docs/PUBLISHING-KIKOLIB.md`.

## 0.3.0 - yaml_lite leaves kikolib

`yaml_lite` is removed from kikolib (a YAML reader does not belong in the shared base). kiko-lite keeps the
code as its own private module `kiko_lite/yaml_lite.py` (needed by `kiko import` of an old kiko.yaml and by
the models/keys exchange reader). Breaking for any consumer that does `from kikolib import yaml_lite`: it must
carry its own copy. No other module changed.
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
