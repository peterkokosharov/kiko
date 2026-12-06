# STATUS - rust/python/kikokernel

Purpose: standard-library ctypes wrapper of `libkiko_kernel` plus a small prototype gateway app. `__init__.py`
exports ClientGone, KernelError, ServerStopped, SseEvent, SseParser, load, sse_encode.

State: partial - works as a prototype, not wired into the real gateway
Evidence:
- `git log -1 -- rust/python/kikokernel` = 5a09872 2026-12-05.
- `_ffi.py` 362 lines (`Kernel` class line 145, `_default_lib_path` 344, `load()` 354), `_client.py` 203,
  `_server.py` 280, `_sse.py` 129, `gateway.py` 223 (`main()` line 212, requires `--config`).

What works: used by `tests/py` (S01-S18, e.g. `test_s17_gateway.py`). Not verified: no test run; needs the built .so.

Missing / known gaps:
- Relation to kiko_lite: none. No file under `gateway/`, `packaging/` or `tools/` imports `kikokernel` (grep).
  `gateway.py` is an independent mini app (/health, /v1/models, chat), not kiko_lite running on the kernel.
- Only hook in the main tree: `gateway/tests/kiko/test_kikolib_stdlib_only.py:22`
  (`OPTIONAL = {"kikokernel": "kernel_impl.py"}`); `kernel_impl.py` does not exist in `gateway/kikolib`.
- Not shipped: not in the .deb, the Windows installer or any wheel; no pyproject.
- `__pycache__/` in the working tree (ignored by `rust/.gitignore`).

Docs accuracy: no README here; the `__init__.py` docstring is accurate.

Duplicates / overlaps: client, server, SSE overlap `gateway/kikolib` (same concepts: Server, Client, SseParser). The
kernel is meant as an optional native backend that is never selected today.

Next steps:
1. After the owner's scope decision (rust/STATUS.md, next step 1): write `kernel_impl.py` via lib-kit S08-S10.

Audited: 2026-12-06, read-only; evidence = file:line / git log
