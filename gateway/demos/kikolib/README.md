# kikolib demos

Tiny programs, one idea each. Every demo runs as is, from any folder, with only the standard library:

    python -I gateway/demos/kikolib/demo_sse_stream.py

| Demo | Shows |
|---|---|
| `demo_json_server.py` | JSON HTTP server: `server.App`, routes with `{name}`, `serve()` until Ctrl+C (`PORT=0` = free port) |
| `demo_http_retry.py` | HTTP client (`http.client()`) with `retry.send_with_retry` against a local server that fails twice |
| `demo_sse_stream.py` | Server-Sent Events: `StreamResponse` + `sse.encode` on the server, `iter_lines` + `sse.iter_events` on the client |
| `demo_websocket_echo.py` | WebSocket echo server with `websocket.route` (the client is a raw socket: kikolib has no WS client) |
| `demo_toml_config.py` | `tomlwrite.set_value` (comments survive) and `config.load_config` / `config.get` |
| `demo_yaml_config.py` | `yaml_utils.load` / `dump` on a LiteLLM-style config; a tag is refused |
| `demo_dotenv.py` | `.env` parsing and `dotenv.WatchedFile` |
| `demo_keystore.py` | `keystore.get_secret`: environment first, then the OS secret store |
| `demo_factory.py` | pluggable parts: `factory.register` / `choose` / `report` |

Each demo puts `gateway/` (the folder that holds `kikolib/`) on `sys.path` in its first import line; in your own
project, copy `kikolib/` next to your program and drop that line. Nothing listens beyond 127.0.0.1.

Tests: `gateway/tests/kiko/test_kikolib_demos.py` runs every demo (`cd gateway && pytest tests/kiko/test_kikolib_demos.py`).
The user guide is `docs/gateway/kikolib/USER-GUIDE.md`.
