# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
"""Python ctypes wrapper for libkiko_kernel (stdlib only).

What and why: Python owns configuration and the gateway app, but the hot system path lives in Rust.
This package loads the shared library with ctypes and exposes a small Python API. It keeps the ABI
check and error mapping in one place so the rest of the app does not touch raw C types.
"""

from ._ffi import ClientGone, KernelError, ServerStopped, load
from ._sse import SseEvent, SseParser, sse_encode

__all__ = ["ClientGone", "KernelError", "ServerStopped", "SseEvent", "SseParser", "load", "sse_encode"]
