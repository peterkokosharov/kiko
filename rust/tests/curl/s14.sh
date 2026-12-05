#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4, claude-sonnet-5-5
. "$(dirname "$0")/lib.sh"

echo "== service checks"
SKIPPED=""
if command -v systemd-analyze >/dev/null 2>&1; then
  systemd-analyze verify service/kiko-kernel.service 2>&1 | tail -n 20 || true
  # systemd-analyze may warn about missing paths in container; fail only on hard errors
  if systemd-analyze verify service/kiko-kernel.service 2>&1 | grep -qi "Failed"; then
    fail "systemd-analyze verify reported failure"
  fi
else
  # not a silent pass: say so here and again in the last line
  SKIPPED=" (systemd-analyze unit check SKIPPED: tool not installed)"
  echo "SKIPPED: systemd-analyze not installed, service unit not verified"
fi

sh -n service/kiko_kernel

python3 - <<'PY'
import plistlib, pathlib
p = pathlib.Path('service/net.kiko.kernel.plist')
d = plistlib.loads(p.read_bytes())
args = d.get('ProgramArguments', [])
assert args[1:4] == ['-m','kikokernel.gateway','--config'], args
assert args[-1].endswith('kernel.toml'), args
print('plist ok')
PY

echo "== budgets"
bash tests/budget.sh

echo "s14 ok$SKIPPED"
