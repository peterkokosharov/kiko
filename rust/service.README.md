<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/service (sidecar README)

Sidecar: `rust/service/` is hash-checked (`lib-kit/KIT.sha256`); no file may be added inside it. State: section
"rust/service" in [STATUS.md](STATUS.md).

Install files for running the Python gateway app (`python/kikokernel/gateway.py`) that loads the kernel library:

| File | Platform | What |
|---|---|---|
| `kiko-kernel.service` | Linux | systemd unit (sd_notify READY/WATCHDOG done by the app) |
| `kiko_kernel` | FreeBSD | rc.d script under daemon(8) |
| `net.kiko.kernel.plist` | macOS | launchd daemon, user `_kiko`; not tested on macOS |
| `kernel.toml` | all | sample config (`[server]` host 127.0.0.1, port 4000, limits, upstream, key_file); no secrets |

Check (not verified here, needs a Unix box with systemd): `bash tests/curl/s14.sh` runs `systemd-analyze verify`,
`sh -n` on the rc.d script and a plistlib parse. Green = "s14 ok". Install lines are in each file's header.
This is a different service from `gateway/tools/kiko-lite.service` (pure-Python kiko-lite).
