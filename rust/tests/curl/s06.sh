#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
#
# curl check for S06: parse mock streaming chat with SseParser.

. "$(dirname "$0")/lib.sh"

start_mock

curl -sN -H "$AUTH" -H 'Content-Type: application/json' \
  --data '{"model":"mock","stream":true,"messages":[{"role":"user","content":"hi"}]}' \
  "$MOCK/v1/chat/completions" > "$_TMP/stream.txt"

python3 - <<'PY' "$_TMP/stream.txt" "$KIKO_KERNEL_LIB" "$ROOT/python"
import sys, ctypes
path, lib_path, py = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, py)
from kikokernel import SseParser
lib = ctypes.CDLL(lib_path)
p = SseParser(lib)
events = []
with open(path, 'rb') as f:
    for raw in f:
        line = raw.decode('utf-8').rstrip('\r\n')
        ev = p.feed(line)
        if ev is not None:
            events.append(ev)
last = p.finish()
if last is not None:
    events.append(last)
p.close()
assert len(events) == 4, len(events)
assert events[-1].data == '[DONE]', events[-1].data
print('ok')
PY

echo "s06 ok"
