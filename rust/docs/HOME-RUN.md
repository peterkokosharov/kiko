<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# HOME-RUN - the convict run on the home Linux box, step by step

**NOT TESTED.** Written on a machine without Docker/Podman/OpenCode/Rust. Steps 3, 4, 6, 7 and 8 are the first real
test of the kit: if one fails, stop there and give its output to Claude (one session) to fix the kit, then go on.
Assumes: Linux Mint 22 (or any Linux with glibc >= 2.36) x86_64, podman (or docker: write `docker` for `podman`),
git, Claude Code logged in, about 10 GB free disk. One command per step. `Check:` = what you should see.
`If not:` = what to do. Copy each command whole.

## A. Once: get the kit ready

1. **Bring the repo home** (on the work laptop, from the Claude prompt):
   `! git -C /c/private/kiko-rs bundle create /c/private/kiko-rs.bundle --all` - then copy `kiko-rs.bundle` to the
   home box `~/` (USB stick or your usual way).
   Check: the file is about 75 KB. If not: ask Claude.

2. **Clone it at home:** `git clone ~/kiko-rs.bundle ~/kiko-rs && git -C ~/kiko-rs log --oneline | head -3`
   Check: the top line says `kit: rework to Rust shared library kernel`. If not: repeat step 1.

3. **Build the image** (10-20 min): `cd ~/kiko-rs/container && podman build --build-arg UID=$(id -u) -t kiko-rs-convict .`
   Check: it ends with `COMMIT kiko-rs-convict` and a hash (docker: `naming to ... kiko-rs-convict`).
   If not: run it once more (downloads flake); still red = send the last 40 lines to Claude.

4. **Smoke the image:** `podman run --rm kiko-rs-convict bash -c 'cargo --version; python3 --version; curl-config --version; opencode --version; tinyproxy -v; systemd-analyze --version | head -1'`
   Check: six version lines, none says "not found"; python is 3.11 or newer. If not: send the output to Claude.

5. **Secrets file** (opens the editor; write `NVIDIA_API_KEY=` + your key, and a second line
   `OPENCODE_API_KEY=` + key only if Iceman needs one; save with Ctrl+O, Enter, Ctrl+X):
   `mkdir -p ~/exp/secrets && install -m 600 /dev/null ~/exp/secrets/kiko-rs.env && nano ~/exp/secrets/kiko-rs.env`
   Check: `stat -c %a ~/exp/secrets/kiko-rs.env` prints `600`. If not: `chmod 600 ~/exp/secrets/kiko-rs.env`.

6. **Pick the model ids:** `podman run --rm --env-file ~/exp/secrets/kiko-rs.env kiko-rs-convict opencode models`
   Check: a list with Iceman's id and `nvidia/nvidia/nemotron-3-super-120b-a12b`. Then put Iceman's id in place of
   `CHANGE-ME`: `nano ~/kiko-rs/container/team.env`, and commit it: `git -C ~/kiko-rs commit -qam "team: model ids"`.
   If not (no list, network error): send the output to Claude.

7. **Check the judge:** `echo 'Answer with the single word ACCEPT' | claude -p --model opus`
   Check: `ACCEPT`. If not: run `claude` once and log in, then repeat.

8. **Check the mock upstream once** (the fixture all tests use; no Rust needed):
   `podman run --rm -v ~/kiko-rs:/repo:ro -w /repo kiko-rs-convict python3 -B -c "import sys; sys.path.insert(0,'tests/py'); import kktest; m=kktest.Mock(); m.__enter__(); print(m.get('/v1/models')); m.__exit__()"`
   Check: one line starting with `b'{"object":"list","data":[{"id":"mock-small"`. If not: send the output to Claude.

## B. The run

9. **Trial: step S01 only** (about 15-45 min): `~/kiko-rs/container/run.sh --only S01`
   Check: the last line is `results: /home/<you>/exp/kiko-rs/results/<run>`, and
   `cat ~/exp/kiko-rs/results/latest/run/METRICS.md` shows `| S01 | ACCEPT |` (or `GAVE UP` - then read step 13 first).
   If not (it stops at once): the line before says why (missing image, secrets mode, CHANGE-ME, dirty clone).
   If agents get no network: `grep -i denied ~/exp/kiko-rs/results/latest/proxy.log` names the host - send it to
   Claude, or run once with `NET=open ~/kiko-rs/container/run.sh --only S01` (no egress limit; your choice).

10. **Full run** (time box 8 h; runs alone, you can leave):
    `nohup ~/kiko-rs/container/run.sh > ~/exp/kiko-rs/driver.out 2>&1 &`
    Check: `tail -n 3 ~/exp/kiko-rs/current/run/LOG.md` shows `RUN START` and `S01 a1 coder start`.
    If not: `cat ~/exp/kiko-rs/driver.out`.

11. **Watch (optional, max 5 min, do not steer):** `tail -f ~/exp/kiko-rs/current/run/LOG.md` (Ctrl+C = stop watching only).
    Check: lines `S0x aN verdict ACCEPT/REJECT` appear about every 15-60 min.

12. **Stop early (kill switch):** `~/kiko-rs/container/stop.sh` (add `--revoke` to lock the key file too).
    Check: `stopped.` and, within a minute, `podman ps --filter label=kikors=1` shows no containers.
    If not: `podman kill $(podman ps -q --filter label=kikors=1)`.

## C. After the run

13. **Read the result:** `cat ~/exp/kiko-rs/results/latest/run/METRICS.md; tail -n 20 ~/exp/kiko-rs/results/latest/run/LOG.md`
    Check: one row per step; the go/no-go of `docs/PLAN.md` section 14 can be read off it.
    A `LEAK` or `CRITICAL` line = do not merge anything; tell Claude.

14. **Final Opus audit of the whole run** (owner rule: no merge without it):
    `cd ~/exp/kiko-rs/results/latest && claude "Audit this convict run of kiko-kernel read-only: git bundle kiko-rs.bundle (clone it to /tmp), run/ logs, docs/PLAN.md sections 6, 9 and 14, include/kiko_kernel.h. Focus: FFI safety, secrets, budgets. Write AUDIT.md here: per step accept/fix, findings by severity, go/no-go."`
    Check: `AUDIT.md` exists in that folder.

15. **Take the accepted work into your clone (by hand):**
    `cd ~/kiko-rs && git fetch ~/exp/kiko-rs/results/latest/kiko-rs.bundle convict:convict-run && git log --oneline main..convict-run`
    Check: the commits listed; tags `step-Sxx` mark accepted steps. Merge what AUDIT.md accepts:
    `git merge --no-ff convict-run` (or cherry-pick single commits). Then the full gate once more:
    `podman run --rm --userns keep-id -v ~/kiko-rs:/repo -w /repo kiko-rs-convict convict-gate S14`
    Check: the last line is `GATE: GREEN` (if fewer steps were accepted, use the last accepted step, e.g. `S10`).

16. **Try it as a real service** (optional; only if S13 and S14 were accepted; needs sudo):
    `cd ~/kiko-rs && sudo install -D -m 755 target/release/libkiko_kernel.so /usr/local/lib/kiko-kernel/libkiko_kernel.so && sudo mkdir -p /usr/local/lib/kiko-kernel/python && sudo cp -r python/kikokernel /usr/local/lib/kiko-kernel/python/ && sudo install -D -m 644 service/kernel.toml /usr/local/etc/kiko-kernel/kernel.toml && echo dummy-key | sudo install -m 600 /dev/stdin /usr/local/etc/kiko-kernel/upstream.key && sudo install -m 644 service/kiko-kernel.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl start kiko-kernel && sleep 2 && curl -s 127.0.0.1:4000/health`
    Check: `{"status":"ok"}`. If not: `journalctl -u kiko-kernel -n 30 --no-pager` and send it to Claude
    (`GLIBC_2.36 not found` = the box is older than Debian 12; tell Claude).
    Remove it again: `sudo systemctl stop kiko-kernel; sudo rm -rf /etc/systemd/system/kiko-kernel.service /usr/local/lib/kiko-kernel /usr/local/etc/kiko-kernel; sudo systemctl daemon-reload`

17. **Clean up:** `podman rm -f kikors-proxy; podman network rm kikors-int; podman volume rm kikors-cargo; rm -rf ~/exp/kiko-rs/work-*`
    Check: no error (an error for something already gone is fine). Keep `~/exp/kiko-rs/results/` until merged.

Where things are during a run: work copy `~/exp/kiko-rs/current` (a throwaway clone, no remote), driver log
`run/LOG.md`, task cards `run/cards/`, gate output `run/gates/` (the `RED:` lines say what failed), reviews
`run/reviews/` (Nemotron + Opus), agent transcripts `run/transcripts/`, per-step table `run/METRICS.md`, proxy log
`~/exp/kiko-rs/proxy-<run>/proxy.log`. FreeBSD and macOS are NOT part of this run (`docs/PLAN.md` section 11).
