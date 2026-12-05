#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4, claude-sonnet-5-5
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="$ROOT/python${PYTHONPATH:+:$PYTHONPATH}"
export KIKO_KERNEL_LIB="${KIKO_KERNEL_LIB:-$ROOT/target/release/libkiko_kernel.so}"
export PYTHONDONTWRITEBYTECODE=1

TMP="$(mktemp -d)"
PIDS=()
cleanup(){ for p in "${PIDS[@]:-}"; do kill "$p" 2>/dev/null || true; done; rm -rf "$TMP"; }
trap cleanup EXIT

budget(){
  local name="$1" value="$2" limit="$3"
  local ok=OK
  awk "BEGIN{exit !($value <= $limit)}" || ok=OVER
  echo "BUDGET $name $value $limit $ok"
  [ "$ok" = "OK" ]
}

# start mock
python3 tests/mock_upstream.py --port 0 >"$TMP/mock" 2>"$TMP/mock.err" & PIDS+=("$!")
# wait (up to 10 s) until the mock has printed its address
wait_for(){ local file="$1" pattern="$2" i
  for i in $(seq 1 100); do grep -qE "$pattern" "$file" 2>/dev/null && return 0; sleep 0.1; done
  return 1; }
wait_for "$TMP/mock" '[0-9.]+:[0-9]+' || { echo "mock did not start" >&2; exit 1; }
MOCK="http://$(grep -oE '[0-9.]+:[0-9]+' "$TMP/mock" | head -n1)"
KEY="test-key-canary-0001"
printf '%s' "$KEY" > "$TMP/key"
cat > "$TMP/kernel.toml" <<TOML
[server]
host = "127.0.0.1"
port = 0
max_connections = 64
drain_seconds = 1
[upstream]
base_url = "$MOCK/v1"
key_file = "$TMP/key"
timeout_seconds = 10
[retry]
attempts = 2
base_delay_ms = 10
max_delay_ms = 20
budget_seconds = 2
jitter = false
TOML

python3 -m kikokernel.gateway --config "$TMP/kernel.toml" >"$TMP/gw.out" 2>"$TMP/gw.err" & PIDS+=("$!")
wait_for "$TMP/gw.out" 'listening on [^ ]+' || { echo "gateway did not start" >&2; cat "$TMP/gw.err" >&2; exit 1; }
ADDR="$(grep -oE 'listening on [^ ]+' "$TMP/gw.out" | tail -n1 | awk '{print $3}')"
[ -n "$ADDR" ] || { echo "gateway did not start" >&2; exit 1; }
GPID=$(pgrep -f "kikokernel.gateway --config $TMP/kernel.toml" | head -n1)

rss_kb(){ awk '/VmRSS/{print $2}' /proc/$1/status 2>/dev/null || echo 0; }
fds(){ ls /proc/$1/fd 2>/dev/null | wc -l | tr -d ' '; }
threads(){ awk '/Threads/{print $2}' /proc/$1/status 2>/dev/null || echo 0; }

sleep 1
idle_rss=$(rss_kb "$GPID")
idle_threads=$(threads "$GPID")
idle_fds=$(fds "$GPID")

# 1000-request soak
for i in $(seq 1 1000); do curl -sS "http://$ADDR/health" > /dev/null; done
sleep 1
soak_rss=$(rss_kb "$GPID")
soak_fds=$(fds "$GPID")
rss_growth=$((soak_rss - idle_rss))

# 20 concurrent streams
stream_pids=()
for i in $(seq 1 20); do
  curl -sN --max-time 3 -H 'Content-Type: application/json' \
    --data-binary '{"model":"m","stream":true,"messages":[{"role":"user","content":"hi"}]}' \
    "http://$ADDR/v1/chat/completions" > "$TMP/stream.$i" 2>/dev/null &
  stream_pids+=("$!")
done
stream_ok=0
for i in $(seq 1 20); do
  wait "${stream_pids[$((i-1))]}" || true
  # a stream succeeded when it carried the final [DONE] event
  if grep -qF 'data: [DONE]' "$TMP/stream.$i"; then stream_ok=$((stream_ok+1)); fi
done
echo "streams ok: $stream_ok/20"
[ "$stream_ok" -eq 20 ] || { echo "only $stream_ok of 20 streams succeeded" >&2; exit 1; }
sleep 1
streams_rss=$(rss_kb "$GPID")
streams_fds=$(fds "$GPID")

# overhead median (rough): 50 /health timings in ms
python3 - <<PY > "$TMP/times.txt"
import time, urllib.request
url='http://$ADDR/health'
vals=[]
for _ in range(50):
    t=time.perf_counter(); urllib.request.urlopen(url,timeout=2).read(); vals.append((time.perf_counter()-t)*1000)
vals.sort(); print(vals[len(vals)//2])
PY
median_ms=$(cat "$TMP/times.txt")

lib_size=$(stat -c %s "$KIKO_KERNEL_LIB")

budget lib_size_bytes "$lib_size" 1500000
budget idle_rss_kb "$idle_rss" 65536
budget soak_rss_growth_kb "$rss_growth" 32768
budget soak_fds "$soak_fds" 256
budget idle_threads "$idle_threads" 128
budget streams20_rss_kb "$streams_rss" 131072
budget overhead_median_ms "$median_ms" 50

echo "OK"
