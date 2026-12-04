#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# KILL SWITCH for a convict run: marks STOP, kills every container labelled kikors=1 (agents + proxy) and
# stops the driver, which then writes the results (bundle, logs) and exits.
# Usage: stop.sh            stop.sh --revoke   (also makes the secrets file unreadable: chmod 000)
# NOT TESTED (no container engine on the machine where it was written).
set -uo pipefail

EXP="${EXP:-$HOME/exp/kiko-rs}"
SECRETS="${SECRETS:-$HOME/exp/secrets/kiko-rs.env}"
ENGINE="${ENGINE:-$(command -v podman || command -v docker || true)}"

mkdir -p "$EXP"; touch "$EXP/STOP"
if [ -n "$ENGINE" ]; then
  ids="$("$ENGINE" ps -q --filter label=kikors=1)"
  if [ -n "$ids" ]; then "$ENGINE" kill $ids >/dev/null; fi
  "$ENGINE" rm -f kikors-proxy >/dev/null 2>&1
fi
if [ -f "$EXP/driver.pid" ]; then kill -TERM "$(cat "$EXP/driver.pid")" 2>/dev/null; fi
if [ "${1:-}" = "--revoke" ]; then chmod 000 "$SECRETS" && echo "secrets file locked (chmod 600 to unlock)"; fi
echo "stopped. results: $EXP/results/latest"
