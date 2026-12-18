# kikolib

The standard library for small servers: plain Python modules that give a program what the standard library
leaves out when you write a small server or service.

- Threaded HTTP server with a router, an HTTP client with a connection pool and retry
- Server-Sent Events, WebSocket, TOML writing, `.env` files, OS secret stores, a plug-in factory
- `kikolib.logstore` (0.5): stdlib `logging` routed by a `logs.ini` to bounded backends (sqlite, files, stderr, stdout,
  null, memory) with size and age limits, a read API, a CLI and an export/import format
- A safe YAML-subset reader and writer for config files (`yaml_utils`: no tags, no object construction,
  size and depth limits)
- **Standard library only, zero dependencies.** Threads, no asyncio. Python 3.11 or newer.
- Linux, Windows and macOS. Small enough to read in an afternoon.

## Install

```
pip install kikolib
```

```python
import kikolib
print(kikolib.__version__)
```

## Documentation

User guide with runnable demos:
https://github.com/peterkokosharov/kiko/blob/main/docs/gateway/kikolib/USER-GUIDE.md

Changes: https://github.com/peterkokosharov/kiko/blob/main/gateway/kikolib/CHANGES.md

Public API: names without a leading underscore. While the version is 0.x, a minor release may break it
(every break is listed in CHANGES.md); patch releases do not.

## License and support

MIT: free to use, change, cut and sell in your products. Keep the LICENSE text (copyright and permission
notice) with every copy.

Optional, not a condition: if it helps you, mention where it came from.

If something does not work or you do not like it, post in the forum (GitHub Discussions / Issues at
https://github.com/peterkokosharov/kiko); the author will try to fix it. No warranty.
