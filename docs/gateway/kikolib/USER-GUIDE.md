# kikolib user guide

<!-- Source of the guide. Build: python -I tools/kikolib_guide.py  (HTML + PDF next to this file). -->
<!-- The python blocks after "demo:" lines are copied from gateway/demos/kikolib by the build; edit the demo, not the block. -->

kikolib 0.3.2 - the standard library for small servers. Ten minutes to read.

## What it is

kikolib is a folder of plain Python modules that gives a program what the standard library leaves out when you
write a small server or service: a threaded HTTP server with a router, an HTTP client with a connection pool and
retry, Server-Sent Events, WebSocket, TOML writing, a safe YAML reader / writer, `.env` files, OS secret stores
and a plug-in factory.

- **Standard library only, zero dependencies.** Python 3.11 or newer.
- **Threads, no asyncio.** Code reads top to bottom; one thread per connection.
- **The OS does the native work** (ctypes on system libraries, subprocess on system tools).
- **Small.** About 4,800 lines in 16 files. You can read all of it.

It was written for kiko (a local proxy that lets Claude Code talk to other model providers) and is shared by
the author's other tools. Some defaults still say "kiko" (`~/.kiko`, `KIKO_*` variables).

## Install

Pick one:

1. **From PyPI** (the usual way): `pip install kikolib`, then `import kikolib`. It pulls in nothing else.
2. **Copy the folder.** Take `gateway/kikolib/` from the repository
   [github.com/peterkokosharov/kiko](https://github.com/peterkokosharov/kiko) (release tag `kikolib-vX.Y.Z`) and
   put it next to your program. `import kikolib` works, no pip needed. Do not edit the copy.
3. **The kiko .deb** (Debian, Mint, Q4OS) installs kikolib as part of kiko under `/opt/kiko/gateway/kikolib`.

To check a copied folder is unmodified, keep its `SHA256SUMS` and run `python gateway/tools/kikolib_manifest.py check <copy>/kikolib`
(on Windows add `<dir>/kikolib/** text eol=lf` to your `.gitattributes`, so git does not change line endings).

All demos below live in `gateway/demos/kikolib/` and run as is: `python -I demo_json_server.py`. Their first
import line only puts the folder that holds `kikolib/` on `sys.path`; drop it in your own program.

## Modules

| Module | What it gives you |
|---|---|
| `server` | threaded HTTP/1.1 server, router, `serve()` with signals, systemd notify, RSS limit, graceful drain |
| `http` | HTTP client: keep-alive pool, streamed lines, proxy CONNECT, OS trust store |
| `winhttp` | the same client interface over WinHTTP (Windows proxy / PAC); the default on Windows |
| `retry` | backoff with jitter, `Retry-After`, a soft time budget |
| `sse` | Server-Sent Events: encode, ping, parse |
| `websocket` | RFC 6455 WebSocket server on top of `server` |
| `config` | paths, ports and typed settings from `kiko.toml` (read with `tomllib`) |
| `tomlwrite` | change one TOML key and keep comments; atomic write |
| `yaml_utils` | safe YAML-subset reader and writer (`load`, `dump`) for config files |
| `dotenv` | `.env` reader and a watched file |
| `keystore` | secrets: environment first, then the OS store |
| `factory` | register several implementations of one thing, pick the best that works |
| `posix` | signals, RSS, `sd_notify`, private (0600) atomic writes |
| `logs` | log file handler and old-log pruner |
| `tokens` | rough token estimate for LLM requests (not a tokenizer) |

### server: a JSON HTTP server

`App` holds the routes; a handler takes a `Request` and returns `JsonResponse`, `StreamResponse` or a WebSocket
upgrade. `{name}` matches one path segment, `{name:path}` the rest. `serve()` blocks until SIGTERM / Ctrl+C,
then waits for running requests. For tests or embedding use `Server(app, host, port)` as a context manager
(port 0 = a free port). Called without `host` / `port`, `Server()` and `serve()` take the `[proxy]` address
from `~/.kiko/kiko.toml` (or `KIKO_CONFIG_DIR`); with no such file that is 127.0.0.1 and port 4000. Pass both
in your own program. A server reachable from browsers should set
`app.browser_guard = True` (refuses cross-site requests).

<!-- demo: demo_json_server.py -->
```python
"""Minimal JSON HTTP server: two routes, serve() until Ctrl+C. PORT=0 picks a free port."""
import os, sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import server

app = server.App()


@app.route("GET", "/hello/{name}")
def hello(req):
    return server.JsonResponse({"hello": req.params["name"]})


@app.route("POST", "/echo")
def echo(req):
    return server.JsonResponse({"you_sent": req.json()})


server.serve(app, "127.0.0.1", int(os.environ.get("PORT", "8080")), ready=lambda s: print(s.url, flush=True))
```

### http and retry: a client that tries again

`http.client()` returns the backend picked by the factory (WinHTTP on Windows, `http.client` + `ssl` elsewhere;
`KIKO_HTTP_IMPL=stdlib` forces the second). `request(method, url, headers, body, timeout, stream)` returns a
`Response` with `status`, `headers`, `read()`, `json()` and `iter_lines()`. `retry.send_with_retry` repeats the
call on connection errors and on 408/429/5xx, but never after a body byte was read, so a stream stays intact.
With the stdlib backend a proxy from `HTTPS_PROXY` / `HTTP_PROXY` is reached in plain text, even when its URL
says `https://`: `CONNECT` and any proxy credentials go unencrypted; the request to an `https://` server inside
the tunnel is still TLS.

<!-- demo: demo_http_retry.py -->
```python
"""HTTP client with retry: a local server answers 503 twice, the client retries and gets 200."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import http, retry, server

app, calls = server.App(), []


@app.route("GET", "/flaky")
def flaky(req):
    calls.append(req.path)
    ok = len(calls) > 2
    return server.JsonResponse({"ok": ok}, status=200 if ok else 503, headers={"Retry-After": "0"})


with server.Server(app, "127.0.0.1", 0) as srv:
    policy = retry.RetryPolicy(attempts=5, base_delay=0.1, budget=10)
    resp, attempts = retry.send_with_retry(lambda: http.client().request("GET", srv.url + "/flaky", timeout=5), policy)
    print(resp.status, resp.json(), "after", attempts, "attempts")
```

### sse: streaming events

<!-- demo: demo_sse_stream.py -->
```python
"""Server-Sent Events: the server streams three events, the client reads them line by line."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import http, server, sse

app = server.App()


@app.route("GET", "/events")
def events(req):
    return server.StreamResponse(sse.encode("tick", {"n": n}) for n in range(3))


with server.Server(app, "127.0.0.1", 0) as srv:
    with http.client().request("GET", srv.url + "/events", stream=True, timeout=5) as resp:
        for ev in sse.iter_events(resp.iter_lines()):
            print(ev.event, ev.data)
```

### websocket: an echo server

`websocket.route(app, path, **options)` registers the endpoint; the function runs in the connection's thread
and owns `recv()`. Sends may come from any thread. Options include `max_message`, `ping_interval`,
`idle_timeout`, `origins` and `subprotocols`. kikolib has only the server side; the demo uses a raw socket as client.

<!-- demo: demo_websocket_echo.py -->
```python
"""WebSocket echo server (kikolib.websocket). kikolib has no WebSocket client, so a raw socket plays one."""
import base64, os, socket, sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # kikolib/
from kikolib import server, websocket

app = server.App()


@websocket.route(app, "/ws")
def echo(ws, req):
    while (msg := ws.recv()) is not None:
        ws.send(msg)


with server.Server(app, "127.0.0.1", 0) as srv, socket.create_connection((srv.host, srv.port), timeout=5) as s:
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall(f"GET /ws HTTP/1.1\r\nHost: {srv.host}:{srv.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
              f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
    print(s.recv(1024).split(b"\r\n")[0].decode())                 # HTTP/1.1 101 Switching Protocols
    s.sendall(bytes([0x81, 0x80 | 5]) + b"\0\0\0\0" + b"hello")     # one masked text frame (all-zero mask)
    print("echo:", s.recv(1024)[2:].decode())                       # server frames: 2-byte header, no mask
```

### config and tomlwrite: settings in a TOML file

Reading uses `tomllib`. `tomlwrite.set_value(path, section, key, value)` and `remove_key` change one line, keep
comments, order and line endings, and refuse what they cannot write safely (`TomlWriteError`). The file is
replaced atomically.

<!-- demo: demo_toml_config.py -->
```python
"""TOML config: write keys with tomlwrite (comments survive), read them back with config / tomllib."""
import sys, pathlib, tempfile; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import config, tomlwrite

with tempfile.TemporaryDirectory() as tmp:
    env = {"KIKO_CONFIG_DIR": tmp}                                  # where kiko.toml lives (default ~/.kiko)
    path = config.toml_path(env)
    path.write_text("# my settings\n[kiko]\nbase_port = 4000  # proxy = base, web = base + 1\n", encoding="utf-8")
    tomlwrite.set_value(path, "kiko", "base_port", 5000)            # update in place, both comments stay
    tomlwrite.set_value(path, "app", "greeting", "hi")              # new section and key
    cfg = config.load_config(env)
    print(path.read_text(encoding="utf-8"), end="")
    print("base_port =", config.base_port(cfg), "| app.greeting =", config.get("app.greeting", config=cfg))
```

### yaml_utils: YAML config files

`load(text)` reads the YAML that config files use (LiteLLM's `config.yaml`, for example): mappings, lists,
plain and quoted scalars, comments, one-line `[...]` / `{...}`, and `|` / `>` block scalars. It returns only
dicts, lists, str, int, float, bool and None; typing follows PyYAML's `safe_load`, except that dates / times
and base-60 numbers (`1:30`) stay strings. Anchors, aliases, tags and several documents raise `YAMLError`,
whose `.line` is the line number. Hostile input is cut off by `max_chars` (default 128 Ki characters) and
`max_depth` (default 64); any input at the size limit is read or refused in well under a second. `dump(obj)` writes block YAML that `load` and PyYAML
read back to the same values; `comments=[...]` puts `#` lines on top. Comments in a file read with `load` are
not kept by `dump`. Strings longer than 1024 characters are always written quoted.

<!-- demo: demo_yaml_config.py -->
```python
"""YAML config: read a LiteLLM-style file safely, change it, write it back (comments are not kept)."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import yaml_utils

text = """model_list:            # one entry per model
  - model_name: fast
    litellm_params: {model: openai/small, api_key: os.environ/OPENAI_API_KEY, timeout: 30}
prompt: |
  Be brief.
  Answer in English.
"""
conf = yaml_utils.load(text)                                    # dicts, lists, str/int/float/bool/None only
conf["model_list"][0]["litellm_params"]["timeout"] = 60
print(yaml_utils.dump(conf, comments=["written by demo_yaml_config.py"]), end="")
try:
    yaml_utils.load("a: !!python/object:os.system x")           # tags, anchors, aliases: refused, never run
except yaml_utils.YAMLError as e:
    print("refused:", e)
```

### dotenv: `.env` files

<!-- demo: demo_dotenv.py -->
```python
"""Reading a .env file: values stay in the object (os.environ is never touched); a changed file is re-read."""
import sys, pathlib, tempfile; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # kikolib/
from kikolib import dotenv

print(dotenv.parse('# comment\nAPI_KEY=abc123\nexport NAME="Kiko Lite"\n'))
with tempfile.TemporaryDirectory() as tmp:
    env_file = pathlib.Path(tmp, ".env")
    env_file.write_text("TOKEN=first\n", encoding="utf-8")
    watched = dotenv.WatchedFile(env_file, ttl=0)            # ttl=0: look at the file on every get()
    print(watched.get("TOKEN"), "version", watched.version())
```

### keystore: secrets

`get_secret(name)` reads the environment first, then the OS secret store: Windows Credential Manager, macOS
Keychain, `secret-tool` (GNOME / KDE), `kwallet-query` (KDE), or DCOP `kwalletd` (TDE / Q4OS). Values are never
logged. `KIKO_KEYSTORE_IMPL=<name>` pins one store.

<!-- demo: demo_keystore.py -->
```python
"""Secret lookup: environment first, then the OS store (Credential Manager, Keychain, secret-tool, KWallet, DCOP)."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import factory, keystore

env = {"DEMO_API_KEY": "sk-from-env"}                       # normally os.environ (the default)
print("DEMO_API_KEY ->", keystore.get_secret("DEMO_API_KEY", env=env))
print("stores on this machine:", [name for name, _ in factory.available("keystore")] or "none")
# keystore.set_secret("DEMO_API_KEY", "sk-...") writes to the first store; KIKO_KEYSTORE_IMPL=<name> pins one
```

### factory: pluggable parts

Every swappable part (HTTP backend, key store, server) is registered with a probe and a priority.
`choose(kind)` takes an explicit override, else the environment variable `KIKO_<KIND>_IMPL`, else the
implementation with the lowest priority number whose probe passes. `report()` tells why.

<!-- demo: demo_factory.py -->
```python
"""Pluggable parts: two implementations of one kind; the factory picks the best one whose probe is OK."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import factory

factory.register("greeter", "fancy", probe=lambda: (False, "needs a GPU"), load=lambda: "*** hi ***", priority=5)
factory.register("greeter", "plain", probe=lambda: (True, "always there"), load=lambda: "hi", priority=10)
print("chosen:", factory.choose("greeter"))                 # lower priority wins, but fancy's probe failed
for row in factory.report():
    if row.get("kind") == "greeter":
        print(row)
```

## Configuration

| Setting | Where |
|---|---|
| config folder | `KIKO_CONFIG_DIR`, else `~/.kiko`; settings file `kiko.toml` in it |
| ports | `[kiko] base_port` (default 4000); `[proxy] port` and others override |
| HTTP backend | `KIKO_HTTP_IMPL=stdlib` or `winhttp` |
| CA bundle | `KIKO_CA_BUNDLE=<pem file>` (also turns WinHTTP off) |
| proxy | `HTTPS_PROXY`, `HTTP_PROXY`, `NO_PROXY` |
| key store | `KIKO_KEYSTORE_IMPL`, `KIKO_KEYSTORE_TIMEOUT` (seconds, default 15) |
| extra Host names | `KIKO_ALLOWED_HOSTS=a.example,b.example` for a non-loopback bind |

Every `config` call reads the file again; a missing or broken file gives the defaults and a logged warning.

## Versioning

`kikolib.__version__` is the version; releases are git tags `kikolib-vX.Y.Z` and, from 0.3.1 on, PyPI uploads
(0.3.1 is the first PyPI release); `CHANGES.md` lists every change. A copied folder is pinned to one version
and checked with `SHA256SUMS`.

Public API: the names without a leading underscore in the modules listed above. While the version is 0.x, a
minor release (0.3 -> 0.4) may break it; patch releases do not. Every break is written in `CHANGES.md`.

0.3.0 removed `yaml_lite` (the only breaking
change since 0.2.x); 0.3.1 is clean-up with no behaviour change; 0.3.2 adds the `yaml_utils` module
(nothing else changes behaviour; a new module adds API, so it is a patch release). A consumer on 0.2.1 that does not import `yaml_lite`
can move to 0.3.2 by re-copying.

kikolib 0.4.0 will come with a native Rust version of some components, usable on Linux and FreeBSD through the native variant.

## Limits

- HTTP/1.1 only: no HTTP/2, no TLS in the server (put it behind a reverse proxy), no chunked request bodies.
- One thread per connection: fine for tens of long connections, not for ten thousand.
- Response bodies are not size-capped (only streamed lines, 16 MiB): meant for trusted upstreams.
- No WebSocket client. No asyncio integration.
- `config` knows kiko's settings table; for your own keys use `config.get("section.key")` or `tomllib`.
- Some keystore tools take the secret on the command line while they run (macOS `security`, TDE `dcop`).
- `yaml_utils` reads a subset of YAML (no anchors, tags, complex keys, multi-line flow or quoted scalars) and
  does not keep comments when it writes. Where it differs from PyYAML: dates and base-60 numbers stay strings;
  text glued to a closing quote (`"x"#y`) and integer keys of 2**61-1 or more are refused.

## License and support

MIT: free to use, change, cut and sell in your products. Keep the LICENSE text (copyright and permission
notice) with every copy.

Optional, not a condition: if it helps you, mention where it came from.

If something does not work or you do not like it, post in the forum (GitHub Discussions / Issues at
[github.com/peterkokosharov/kiko](https://github.com/peterkokosharov/kiko)); the author will try to fix it.
No warranty.
