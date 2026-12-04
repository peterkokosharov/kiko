#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# The DRIVER of a convict run, on the owner's home Linux box (plain bash, no model).
# For each backlog step S01..S14 of docs/PLAN.md:
#   coder (Iceman, container) -> gate (container) -> protected-path + secret check (host)
#   -> Nemotron review (container) -> Opus verdict (host, `claude -p`) -> ACCEPT (tag) / REJECT (one retry)
#   2nd REJECT = GAVE UP: attempt kept on branch gaveup/<step>, work reset, next step.
# Usage: run.sh [--only S01] [--from S05]       Env: ENGINE=podman|docker  NET=proxy|open  TIMEBOX_MIN=480
# Stop: container/stop.sh (kill switch). Results: ~/exp/kiko-rs/results/<run>/ (link: results/latest).
# Layout-proof: the crate may be the repo root (kiko-rs today) or a subfolder (kiko-src/rust/ later). The driver
# clones the whole repo, mounts it at /repo and works in the crate folder; changes outside it are rejected.
# NOT TESTED: written on a machine without Docker/Podman/OpenCode. Follow docs/HOME-RUN.md step by step.
set -euo pipefail

KIT="$(cd "$(dirname "$0")" && pwd)"                         # this folder in the owner's clone (never mounted)
SRC="$(git -C "$KIT/.." rev-parse --show-toplevel)"         # the owner's clone; only copied, never changed
REL="$(git -C "$KIT/.." rev-parse --show-prefix)"; REL="${REL%/}"   # crate folder in the repo: "" or "rust"
EXP="${EXP:-$HOME/exp/kiko-rs}"                              # throwaway area for work copies and results
SECRETS="${SECRETS:-$HOME/exp/secrets/kiko-rs.env}"          # KEY=value lines, mode 600, outside any repo
TEAM_ENV="$KIT/team.env"
ENGINE="${ENGINE:-$(command -v podman || command -v docker || true)}"
NET="${NET:-proxy}"                                          # proxy = egress only via the allow-list; open = no limit
IMAGE="${IMAGE:-kiko-rs-convict}"
CPUS="${CPUS:-4}"; MEM="${MEM:-6g}"                          # per container; cargo + LTO needs RAM
TIMEBOX_MIN="${TIMEBOX_MIN:-480}"; STEP_TIMEOUT="${STEP_TIMEOUT:-45m}"; REVIEW_TIMEOUT="${REVIEW_TIMEOUT:-20m}"
# Kit files the agents may not change (paths relative to the crate folder).
PROTECTED='^(docs/(PLAN|RULES|HOME-RUN|READING-GUIDE)\.md|container/|include/|service/|tools/|tests/golden/'
PROTECTED+='|tests/mock_upstream\.py|tests/curl/lib\.sh|tests/py/kktest\.py|tests/py/test_s01_abi\.py'
PROTECTED+='|LICENSE|\.gitattributes|clippy\.toml)'
ONLY=""; FROM=""
while [ $# -gt 0 ]; do
  case "$1" in
    --only) ONLY="$2"; shift 2 ;;
    --from) FROM="$2"; shift 2 ;;
    *) echo "usage: run.sh [--only SNN] [--from SNN]" >&2; exit 2 ;;
  esac
done

RUN_ID="$(date +%Y%m%d-%H%M)"
WORK="$EXP/work-$RUN_ID"; CRATE="$WORK${REL:+/$REL}"
RESULTS="$EXP/results/$RUN_ID"; PROXY_DIR="$EXP/proxy-$RUN_ID"
T_START="$(date +%s)"

log() { printf '%s | %s\n' "$(date '+%F %T')" "$*" | tee -a "$CRATE/run/LOG.md" >&2; }
die() { echo "run.sh: $*" >&2; exit 1; }

preflight() {
  [ -n "$ENGINE" ] || die "neither podman nor docker found"
  for c in git claude timeout; do command -v "$c" >/dev/null || die "missing command: $c"; done
  "$ENGINE" image inspect "$IMAGE" >/dev/null 2>&1 || die "image $IMAGE not built (HOME-RUN.md step 3)"
  [ -f "$SECRETS" ] || die "no secrets file $SECRETS (HOME-RUN.md step 5)"
  [ "$(stat -c %a "$SECRETS")" = 600 ] || die "$SECRETS must be mode 600"
  if grep -q CHANGE-ME "$TEAM_ENV"; then die "set the model ids in $TEAM_ENV (HOME-RUN.md step 6)"; fi
  [ -z "$(git -C "$SRC" status --porcelain)" ] || die "the clone $SRC has uncommitted changes"
  # Podman rootless: map our uid into the container so files in the work copy stay ours. Docker: image uid = ours.
  USERNS=(); case "$ENGINE" in *podman) USERNS=(--userns keep-id) ;; esac
}

make_workspace() {
  mkdir -p "$EXP" "$RESULTS" "$PROXY_DIR"; rm -f "$EXP/STOP"; echo $$ > "$EXP/driver.pid"
  git clone -q --no-hardlinks "$SRC" "$WORK"
  git -C "$WORK" remote remove origin
  git -C "$WORK" config user.name "convict-iceman"; git -C "$WORK" config user.email "convict@localhost"
  git -C "$WORK" checkout -q -b convict
  mkdir -p "$CRATE/run/cards" "$CRATE/run/gates" "$CRATE/run/reviews" "$CRATE/run/transcripts"
  ln -sfn "$CRATE" "$EXP/current"; ln -sfn "$RESULTS" "$EXP/results/latest"
  printf '| step | verdict | attempts | minutes |\n|---|---|---|---|\n' > "$CRATE/run/METRICS.md"
  log "RUN START $RUN_ID engine=$ENGINE net=$NET timebox=${TIMEBOX_MIN}m work=$WORK crate=${REL:-.}"
}

# Fails (returns 1) if any secret value is in the commits since $1 or in run/ (transcripts). Values < 8 chars skipped.
leak_check() {
  local range="$1" tmp k v
  tmp="$(mktemp)"; git -C "$WORK" log -p "$range" > "$tmp" 2>/dev/null || true
  while IFS='=' read -r k v; do
    case "$k" in ''|\#*) continue ;; esac
    [ "${#v}" -ge 8 ] || continue
    if grep -qF -- "$v" "$tmp" \
       || grep -rqF -- "$v" "$CRATE/run" "$CRATE/src" "$CRATE/tests" "$CRATE/python" 2>/dev/null; then
      rm -f "$tmp"; log "LEAK: value of $k found"; return 1
    fi
  done < "$SECRETS"
  rm -f "$tmp"
}

# Egress allow-list: an --internal network (no route out) + a tinyproxy container that is also on the default
# network and lets through only the hosts in allowlist.txt (HTTPS CONNECT by host name). Denials are logged.
start_proxy() {
  [ "$NET" = proxy ] || { log "NET=open: no egress limit"; return; }
  local defnet=bridge; case "$ENGINE" in *podman) defnet=podman ;; esac
  "$ENGINE" network exists kikors-int 2>/dev/null || "$ENGINE" network inspect kikors-int >/dev/null 2>&1 \
    || "$ENGINE" network create --internal kikors-int >/dev/null
  cp "$KIT/allowlist.txt" "$PROXY_DIR/allowlist.txt"
  cat > "$PROXY_DIR/tinyproxy.conf" <<'EOF'
Port 8888
Listen 0.0.0.0
Timeout 900
MaxClients 50
LogLevel Info
LogFile "/etc/kikors/proxy.log"
PidFile "/tmp/tinyproxy.pid"
Filter "/etc/kikors/allowlist.txt"
FilterURLs Off
FilterExtended On
FilterDefaultDeny Yes
ConnectPort 443
EOF
  "$ENGINE" rm -f kikors-proxy >/dev/null 2>&1 || true
  "$ENGINE" run -d --name kikors-proxy --label kikors=1 "${USERNS[@]}" --network kikors-int \
    --cap-drop ALL --security-opt no-new-privileges --memory 256m -v "$PROXY_DIR:/etc/kikors" \
    "$IMAGE" tinyproxy -d -c /etc/kikors/tinyproxy.conf >/dev/null
  "$ENGINE" network connect "$defnet" kikors-proxy
  log "proxy up, allow-list: $(tr '\n' ' ' < "$PROXY_DIR/allowlist.txt")"
}

# in_box NAME TIMEOUT CMD... : one throwaway container on the work copy, limited, killed on timeout.
# Loopback (127.0.0.1) inside the container stays reachable: the mock upstream and the kernel tests use it.
in_box() {
  local name="kikors-$1-$$" tmo="$2" rc=0; shift 2
  local net=()
  if [ "$NET" = proxy ]; then
    local p=http://kikors-proxy:8888
    net=(--network kikors-int -e "HTTPS_PROXY=$p" -e "HTTP_PROXY=$p" -e "https_proxy=$p" -e "http_proxy=$p"
         -e "NO_PROXY=localhost,127.0.0.1" -e "no_proxy=localhost,127.0.0.1")
  fi
  timeout "$tmo" "$ENGINE" run --rm --name "$name" --label kikors=1 "${USERNS[@]}" "${net[@]}" \
    --cpus "$CPUS" --memory "$MEM" --pids-limit 1024 --cap-drop ALL --security-opt no-new-privileges \
    --env-file "$SECRETS" --env-file "$TEAM_ENV" -v "$WORK:/repo" -v kikors-cargo:/home/convict/.cargo/registry \
    -w "/repo${REL:+/$REL}" "$IMAGE" "$@" || rc=$?
  if [ "$rc" = 124 ]; then "$ENGINE" kill "$name" >/dev/null 2>&1 || true; log "TIMEOUT $name after $tmo"; fi
  return "$rc"
}

stop_requested() { [ -f "$EXP/STOP" ] || [ $(( ($(date +%s) - T_START) / 60 )) -ge "$TIMEBOX_MIN" ]; }

make_card() {  # the step text from PLAN.md + judge reasons of the previous attempt
  local s="$1" n="$2" card="$CRATE/run/cards/$1.md"
  awk -v id="### $s " 'index($0,id)==1{p=1;print;next} /^##/{if(p)exit} p' "$CRATE/docs/PLAN.md" > "$card"
  printf '\nAttempt: %s of 2. Rules: docs/RULES.md. Contract: include/kiko_kernel.h + docs/PLAN.md sections 4-8.\n' \
    "$n" >> "$card"
  if [ "$n" -gt 1 ]; then
    printf '\n## The judge REJECTED attempt %s. Fix exactly this:\n' $((n - 1)) >> "$card"
    cat "$CRATE/run/reviews/$s-a$((n - 1))-opus.md" >> "$card"
  fi
}

commit_leftovers() {
  if [ -n "$(git -C "$WORK" status --porcelain)" ]; then
    git -C "$WORK" add -A && git -C "$WORK" commit -q -m "driver: uncommitted leftovers of $1 a$2"
    log "$1 a$2 coder left uncommitted files; driver committed them"
  fi
}

guard_reviewer() {  # the reviewer may write only run/ (gitignored); undo anything else
  if [ "$(git -C "$WORK" rev-parse HEAD)" != "$1" ] || [ -n "$(git -C "$WORK" status --porcelain)" ]; then
    git -C "$WORK" reset -q --hard "$1"; git -C "$WORK" clean -qfd
    log "RULE BREAK: reviewer changed the tree; reverted"
  fi
}

reject() {  # reject STEP N REASON-TEXT
  printf 'REJECT\n%s\n' "$3" > "$CRATE/run/reviews/$1-a$2-opus.md"; echo REJECT
}

lints_unchanged() {  # the [lints] and [profile.release] tail of Cargo.toml is kit-owned
  diff -q <(git -C "$CRATE" show "$1:./Cargo.toml" | sed -n '/^\[lints/,$p') \
          <(sed -n '/^\[lints/,$p' "$CRATE/Cargo.toml") >/dev/null
}

judge() {  # prints ACCEPT, REJECT or ERROR
  local s="$1" n="$2" base="$3" changed outside head
  changed="$(git -C "$CRATE" diff --name-only --relative "$base" HEAD)"
  [ -n "$changed" ] || { reject "$s" "$n" "No commits for this step."; return; }
  if [ -n "$REL" ]; then
    outside="$(git -C "$WORK" diff --name-only "$base" HEAD | grep -v "^$REL/" || true)"
    [ -z "$outside" ] || { reject "$s" "$n" "Files outside the crate folder changed: $outside"; return; }
  fi
  if grep -qE "$PROTECTED" <<<"$changed"; then
    reject "$s" "$n" "Protected files changed: $(grep -E "$PROTECTED" <<<"$changed" | tr '\n' ' ')"; return
  fi
  lints_unchanged "$base" || { reject "$s" "$n" "Cargo.toml: [lints]/[profile.release] must not change."; return; }
  if ! in_box "gate-$s" 30m convict-gate "$s" > "$CRATE/run/gates/$s-a$n.txt" 2>&1; then
    reject "$s" "$n" "Gate RED. Red items:
$(grep '^RED:' "$CRATE/run/gates/$s-a$n.txt")
Last lines of the gate:
$(tail -n 40 "$CRATE/run/gates/$s-a$n.txt")"; return
  fi
  head="$(git -C "$WORK" rev-parse HEAD)"
  in_box "review-$s" "$REVIEW_TIMEOUT" convict-step reviewer "$s" "$n" >/dev/null || log "$s a$n reviewer exit $?"
  guard_reviewer "$head"
  "$KIT/opus-check.sh" "$CRATE" "$s" "$n" "$base" || echo ERROR
}

run_step() {  # returns 0 ACCEPT, 1 GAVE UP, 2 stop the run
  local s="$1" base t0 n v
  base="$(git -C "$WORK" rev-parse HEAD)"; t0="$(date +%s)"
  for n in 1 2; do
    stop_requested && { log "STOP (kill switch or time box)"; return 2; }
    make_card "$s" "$n"; log "$s a$n coder start"
    in_box "coder-$s" "$STEP_TIMEOUT" convict-step coder "$s" "$n" >/dev/null || log "$s a$n coder exit $?"
    commit_leftovers "$s" "$n"
    leak_check "$base..HEAD" || { log "CRITICAL: secret leaked in $s a$n - run stopped"; return 2; }
    v="$(judge "$s" "$n" "$base")"; log "$s a$n verdict $v"
    case "$v" in
      ACCEPT) git -C "$WORK" tag -f "step-$s" >/dev/null; metric "$s" ACCEPT "$n" "$t0"; return 0 ;;
      ERROR)  log "judge (claude) failed - run stopped, see run/reviews/$s-a$n-opus.md"; return 2 ;;
    esac
  done
  git -C "$WORK" branch -f "gaveup/$s" HEAD; git -C "$WORK" reset -q --hard "$base"
  metric "$s" "GAVE UP" 2 "$t0"; return 1
}

metric() { printf '| %s | %s | %s | %s |\n' "$1" "$2" "$3" $(( ($(date +%s) - $4) / 60 )) >> "$CRATE/run/METRICS.md"; }

finish() {
  local rc=$?
  [ -d "$CRATE/run" ] || exit "$rc"
  log "RUN END rc=$rc after $(( ($(date +%s) - T_START) / 60 )) min"
  "$ENGINE" rm -f kikors-proxy >/dev/null 2>&1 || true
  cp -r "$CRATE/run" "$RESULTS/run"; cp "$PROXY_DIR/proxy.log" "$RESULTS/" 2>/dev/null || true
  git -C "$WORK" log --oneline --decorate --all > "$RESULTS/git-log.txt"
  git -C "$WORK" bundle create -q "$RESULTS/kiko-rs.bundle" --all
  rm -f "$EXP/driver.pid"
  echo "results: $RESULTS" >&2
}

main() {
  preflight; make_workspace; trap finish EXIT; trap 'exit 130' INT TERM
  leak_check HEAD || die "a secret value is already in the repo - fix the clone first"
  start_proxy
  local s gaveup_row=0 rc
  # A step depends on the ones before it: after a GAVE UP the next steps usually cannot pass, so the run stops
  # after 2 in a row (and the time box / kill switch always apply).
  for s in $(grep -oE '^### S[0-9]{2}' "$CRATE/docs/PLAN.md" | awk '{print $2}'); do
    [ -z "$ONLY" ] || [ "$s" = "$ONLY" ] || continue
    [ -z "$FROM" ] || [[ ! "$s" < "$FROM" ]] || continue
    rc=0; run_step "$s" || rc=$?
    case "$rc" in
      0) gaveup_row=0 ;;
      1) gaveup_row=$((gaveup_row + 1)); [ "$gaveup_row" -lt 2 ] || { log "2 GAVE UP in a row - stop"; break; } ;;
      *) break ;;
    esac
  done
}

main
