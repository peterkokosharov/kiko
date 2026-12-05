<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# WORKLOG - one line per commit (docs/RULES.md rule 5)

step | what | why | gate result
--- | --- | --- | ---
kit | plan, rules, container kit, skeleton for the OpenWrt binary | first product idea | not run
kit | rework: shared-library kernel + Python ctypes, ABI header, mock upstream, golden files, service files | owner changed the product (PLAN section 15) | not run (no Rust on the kit machine); mock + golden + curl lib tested with Python 3.14 and curl on Windows
S01 | added ffi ABI (kk_abi_version/version/last_error/selftest panic guard), ctypes wrapper, S01 curl check | first ABI slice so Python can load libkiko_kernel and get safe errors | convict-gate S01: GREEN
S02 | event queue (bounded/drop-oldest), kk_set_log_level/kk_events_next, python next_event/log pump, S02 tests | allow Python to poll kernel logs safely without callbacks | convict-gate S02: GREEN
S03 | HTTP server (bind/accept/parse/respond), ffi server/request exports, python server wrapper, S03 tests | minimal one-request-per-connection server for gateway S03 | convict-gate S03: GREEN
S04 | keep-alive loop, connection limits/stats, 413/411/503, http1.0 close, python stats wrapper, S04 tests | harden server behavior for real gateway use | convict-gate S04: GREEN
S05 | streaming begin/write/ping/end, drain wait in stop, ClientGone/stream() python API, S05 tests | enable SSE-style streaming responses and graceful stop | convict-gate S05: GREEN
S06 | SSE encode/parser + ffi + python SseParser/sse_encode + golden tests | SSE framing needed for gateway streaming | convict-gate S06: GREEN
S07 | upstream HTTP client via libcurl, kk_client/resp ffi, python Client/Response, mock tests | basic upstream requests for gateway forwarding | convict-gate S07: GREEN
S08 | resp next_line/next_event in rust+ffi, basic client streaming plumbing | streaming upstream parsing for gateway | convict-gate S08: GREEN (section enforcement starts at S10)
S11 | tokens estimate_text/messages + ffi + python wrapper + golden/curl tests | fallback token counting for gateway | convict-gate S11: GREEN
S09 | client pool (keep-alive, max_idle, idle_ttl) + connect/timeout plumbing + pool tests | steady upstream connections and bounded memory | convict-gate S09: GREEN
S10 | retry policy/backoff/Retry-After + kk_http_send retry/attempts + python retry opts + tests | reliable upstream retries for gateway | convict-gate S10: GREEN
S12 | websocket accept/recv/send/close (sha1+base64, frames, ping/pong) + ffi/python + tests | server-side WS for gateway clients | convict-gate S12: GREEN
S13 | python gateway app (config/key precedence, /health, /v1/models proxy, chat stream/non-stream, retry, SIGTERM/notify) + curl test | working kernel-based gateway | convict-gate S13: GREEN
S00 | lib kit: lib-kit/ (handoff, steps, RULES-N, budgets, check_kit, check_rules, gate), gate skeletons, PLAN-LIB, header comments (POST retry, kk_resp_read cap 0), kikolib stdlib-only exception | plan rexlib-kikolib-rust 2026-12-05 | check_kit OK; g01 RED (not implemented)
