#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
. "$(dirname "$0")/lib.sh"
start_mock

# 10 requests over one client -> 1 connection
python3 - "$MOCK" "$KEY" <<'PY'
import json, sys, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path('python').resolve()))
from kikokernel import load
mock, key = sys.argv[1], sys.argv[2]
k = load(str(Path('target/release/libkiko_kernel.so').resolve()))
c = k.client()
for _ in range(10):
    r = c.send('GET', mock + '/v1/models', headers=[('Authorization', f'Bearer {key}')])
    r.read_all(); r.free()
r = c.send('GET', mock + '/mock/stats', headers=[('Authorization', f'Bearer {key}')])
st = json.loads(r.read_all()); r.free(); c.free()
assert st['connections'] == 1, st
assert st['requests'] == 11, st
print('ok')
PY
echo "s09 ok"
