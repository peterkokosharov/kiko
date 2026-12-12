<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/python/kikokernel

Prototype Python binding (standard library only) for `libkiko_kernel`, loaded with ctypes.

| File | What |
|---|---|
| `__init__.py` | public API: `load`, `KernelError`, `ClientGone`, `ServerStopped`, `SseEvent`, `SseParser`, `sse_encode`, ... |
| `_ffi.py` | ctypes declarations of every `kk_*` function of `../../include/kiko_kernel.h`; ABI check, error mapping |
| `_server.py`, `_client.py`, `_sse.py` | wrappers for the server, the upstream client and SSE parse/encode |
| `gateway.py` | a mini gateway app (/health, /v1/models, chat) driven by `../../service/kernel.toml`; the only user of the package |

Run (not verified: needs a built library, Unix, Python 3.11+ for tomllib):
`cargo build --release` in `rust/`, then `KIKO_KERNEL_LIB=target/release/libkiko_kernel.so python3 -m unittest discover -s tests/py -t tests/py`
from `rust/`. Green = all tests in `tests/py` pass (52 test functions). Red = first read the failing step file
(`test_sNN_*.py`) and `docs/WORKLOG.md`; a `load()` error usually means the library path or ABI version is wrong.
State: [STATUS.md](STATUS.md).
