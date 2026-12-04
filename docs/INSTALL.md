<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# Install kiko

One procedure. Windows first, Linux at the end. Each step: one action, what you should see, and what to do if not.
Details and background: [`WINDOWS-PORTABLE-INSTALL.md`](WINDOWS-PORTABLE-INSTALL.md), [`INSTALL-LINUX-DETAILS.md`](INSTALL-LINUX-DETAILS.md).

## Windows

kiko needs no admin rights and writes only to its own folder. It talks to Claude through the `claude` CLI, so
**no provider keys are needed on Windows** (the install creates its own local tokens in `data\`).
Run the commands in cmd (not Git Bash: `%USERPROFILE%` is cmd syntax).

1. Python 3.12 or newer (3.14 is what runs today). Run `python --version`.
   Expect `Python 3.1x.x`. If not: install it from https://www.python.org/downloads/ (per-user, no admin).
2. Git and the Claude CLI. Run `git --version` and `claude --version`.
   Expect two version lines. If not: Git from https://git-scm.com/download/win; Claude CLI from
   https://claude.ai/install.ps1 (then run `claude` once and log in).
3. Get kiko: `git clone https://github.com/peterkokosharov/kiko %USERPROFILE%\kiko-src`.
   Expect a folder `kiko-src`. If not: check the network / GitHub login and retry.
4. Get rex (the install copies the gateway files from it): `git clone https://github.com/peterkokosharov/rex %USERPROFILE%\rex`.
   Expect a folder `rex`. If not: same as step 3.
5. Install: `python -I %USERPROFILE%\kiko-src\tools\win\install.py kiko --no-auth`
   (drop `--no-auth` if other programs must present a key; the key is then in `apps\kiko\data\masterkey`).
   Takes about 2 minutes (it builds a private venv and downloads kikolib from PyPI).
   Expect the last lines `installed kiko ... -> C:\Users\<you>\apps\kiko` and `record: ...`.
   If not: the message names the problem; offline? put a `kikolib-*.whl` next to `install.py` and add `--kikolib-wheel <file>`.
6. Start: `python -I %USERPROFILE%\apps\kiko\kiko_chain.py --detach`.
   Expect `chain started in the background: kiko-lite 127.0.0.1:4000`.
   If not: `port ... already in use` means kiko already runs (go to step 7); otherwise read `apps\kiko\data\logs\`.
7. Check: open http://127.0.0.1:4000/health. Expect `{"status":"ok"}`.
   If not: repeat step 6 and read `apps\kiko\data\logs\*.log`; the `claude` CLI must be logged in.
8. Tray icon (optional, stdlib, nothing to download): `python -I %USERPROFILE%\kiko-src\tools\win\install.py tray-tk`.
   Start it from the Start menu entry `kiko tray (tk)`. Expect a round icon in the notification area, green when
   kiko is up. If not: look under the `^` overflow arrow. (The native exe needs the CI artifact `win-kiko-tray.zip`: see `BUILD.md`.)
9. Autostart on (optional, for the native tray): add `--zip win-kiko-tray.zip --autostart` to `install.py tray`.
   It writes `kiko autostart.lnk` in the Startup folder (`Win+R`, `shell:startup`). Autostart off: delete that one shortcut.

Stop: `python -I %USERPROFILE%\apps\kiko\kiko_chain.py --stop`. Expect `stopped chain (pid ...)`; `/health` then fails.
If not: end `python.exe` in Task Manager.

Upgrade: stop it, `git -C %USERPROFILE%\kiko-src pull`, then run the step 5 command again (data and tokens are kept), then step 6.

Uninstall: stop it, `python -I %USERPROFILE%\apps\kiko\uninstall.py --purge` (add the same for `apps\kiko-tray-tk` or
`apps\kiko-tray` if you installed a tray; this also removes its Start-menu entry and any autostart shortcut it made),
then delete `%USERPROFILE%\kiko-src` and `%USERPROFILE%\rex`. Expect `removed ...\apps\kiko` and the folder gone.
If a file is reported `KEPT`, it was edited by hand: delete the folder yourself.

Test copy beside a running kiko: set `KIKO_PORT=4555` and `KIKO_GW_PORT=4556` in the shell before steps 6, 7 and Stop,
and add `--dest <folder>` in step 5 and use that folder in place of `apps\kiko`.

## Linux (Mint, Q4OS, Plasma)

1. Needs `git`, `python3` (3.12+), `curl`, `libsecret-tools` (`sudo apt install -y git python3 curl libsecret-tools`).
2. `git clone https://github.com/peterkokosharov/kiko.git ~/kiko`. Expect the folder `~/kiko`.
3. `cd ~/kiko && bash tray/tools/kiko install`. It asks for `NVIDIA_API_KEY` and `GEMINI_API_KEY` (echo off; keys
   come from build.nvidia.com and aistudio.google.com and go into the desktop keyring, never to a file). Expect a started `kiko-lite` user service.
4. Check: `curl -sS http://127.0.0.1:4000/health` gives `{"status":"ok"}`; `kiko doctor` lists key names only. If not: `kiko restart`, then `kiko doctor`.
5. Stop `systemctl --user stop kiko-lite`; autostart off `systemctl --user disable kiko-lite`.
6. Upgrade: `git -C ~/kiko pull && bash ~/kiko/tray/tools/kiko install`. Uninstall: `kiko uninstall --purge`, then delete `~/kiko`
   (keys stay in the keyring; remove them there if wanted).
