# kiko-lite

A small LLM gateway as a library: an OpenAI- and Anthropic-compatible proxy with model routing, failover and a
billing log. **Standard library only** (plus [kikolib](https://pypi.org/project/kikolib/), also stdlib only).
Python 3.12 or newer; Linux, Windows, macOS.

```
pip install kiko-lite
```

## Quick start

Start a gateway inside your program, stop it on Ctrl+C:

```python
from kiko_runtime_lib import Config, Server

cfg = Config(home="./kiko-home", port=4000, name="my-app", banner=True, no_auth=True)
srv = Server(cfg).start()                       # background thread; returns once listening
print(f"my-app: LLM gateway at {srv.url}/v1")   # OpenAI + Anthropic compatible
try:
    srv.wait()                                  # your own program runs here instead
except KeyboardInterrupt:
    srv.stop()                                  # drains, closes the DB, removes log handlers
```

`no_auth=True` is home mode: loopback only (enforced), no client key; note that any local process or user on the
machine can then use your provider keys through the gateway. For anything else give a `master_key=` (clients send
it as `x-api-key`). Everything the gateway keeps lives in `home`; `./kiko-home/kiko.toml` is read if present.

The `start()` form has no SIGTERM drain on POSIX (use `wait()`/`run()`, or handle SIGTERM yourself and call
`srv.stop()`), and a second Ctrl+C during `stop()` interrupts the teardown.

Or block until Ctrl+C in three lines:

```python
from kiko_runtime_lib import run

run(home="./kiko-home", port=4000, no_auth=True)
```

## Keys

Provider API keys are never written in the program or in `kiko.toml`: use `python -m kiko_lite add-model`, a
`Config(secret=fn)` callable, environment variables, `<home>/.env` or the OS keystore.

## Public API

`Config`, `Server` (`start`, `stop`, `serve_forever`, `wait`, `url`, `port`, `health`, `client`), `run`,
`Gateway` (in-process chat, no server), and the exceptions `ConfigError`, `ServerStopped`, `GatewayError`,
`BackendError`; `kiko_runtime_lib.__version__`. That is all that is promised (0.x). `kiko_lite` is internal;
`python -m kiko_lite` (or the `kiko-lite` command) is its only stable interface.

Source and docs: https://github.com/peterkokosharov/kiko
