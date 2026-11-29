# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Parts of the kiko install target (tools/win/install.py): the private venv with kikolib and the auth mode.

kikolib comes from PyPI (KIKOLIB_SPEC) into <app>/venv; without network from a kikolib-*.whl next to install.py,
or exactly the wheel named by --kikolib-wheel. The auth mode is kept in kiko-chain.json, which kiko_chain.py reads.
Standard library only. See docs/WINDOWS-PORTABLE-INSTALL.md.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RECORD = "install-record.json"
_CHAIN = "kiko_chain.py"
CHAIN_CONFIG = "kiko-chain.json"  # {"auth": true|false}, read by kiko_chain.py
VENV_DIR = "venv"  # private venv of the kiko and tray-py targets
KIKOLIB_SPEC = "kikolib>=0.3.1,<0.4"
KIKOLIB_RANGE = ((0, 3, 1), (0, 4, 0))  # the same range as KIKOLIB_SPEC: lowest allowed, first not allowed


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")


def pip_install(vpy: Path, *args: str) -> subprocess.CompletedProcess:
    """pip install into a private venv: no PIP_* settings of the user, no cache left behind."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("PIP_")}
    return subprocess.run([str(vpy), "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
                           "--no-cache-dir", *args], env=env, capture_output=True, text=True)


def version_in_range(version: str) -> bool:
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
    return bool(m) and KIKOLIB_RANGE[0] <= tuple(int(x) for x in m.groups()) < KIKOLIB_RANGE[1]


def kikolib_sources(wheel: Path | None) -> list:
    """(label, pip arguments) to try in order: the named wheel only, else PyPI, then a wheel next to install.py."""
    if wheel:
        return [(f"wheel {wheel.name}", [str(wheel), "--no-index", "--no-deps"])]
    sources = [("PyPI", ["--retries", "1", "--timeout", "20", KIKOLIB_SPEC])]
    if any(HERE.glob("kikolib-*.whl")):
        sources.append((f"local wheel ({HERE})", ["--no-index", "--find-links", str(HERE), KIKOLIB_SPEC]))
    return sources


def install_kikolib_venv(venv: Path, wheel: Path | None) -> dict:
    """Create the private venv and put kikolib in it; returns the record entry {version, spec, source}."""
    r = subprocess.run([sys.executable, "-m", "venv", str(venv)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("cannot create the private venv:\n" + (r.stdout + r.stderr)[-2000:])
    vpy, errors = venv_python(venv), []
    for label, args in kikolib_sources(wheel):
        print(f"installing {KIKOLIB_SPEC} into {venv} from {label} ...")
        r = pip_install(vpy, *args)
        if r.returncode == 0:
            break
        errors.append(f"{label}: " + (r.stdout + r.stderr).strip()[-800:])
    else:
        raise SystemExit("kikolib could not be installed (no network? put a kikolib-*.whl next to install.py or "
                         "pass --kikolib-wheel):\n" + "\n".join(errors))
    r = subprocess.run([str(vpy), "-I", "-c", "import kikolib; print(kikolib.__version__)"],
                       capture_output=True, text=True)
    version = r.stdout.strip()
    if r.returncode or not version_in_range(version):
        raise SystemExit(f"kikolib in the venv is {version or 'not importable'}; need {KIKOLIB_SPEC}\n{r.stderr}")
    return {"version": version, "spec": KIKOLIB_SPEC, "source": label}


# the serve line of a hand-edited chain from before 2026-11-29: kiko_cmd("serve", ..., "--no-auth")
_OLD_NO_AUTH = re.compile(r'kiko_cmd\("serve",[^\n]*"--no-auth"\)')


def previous_auth(dest: Path) -> bool | None:
    """Auth mode of the install in dest: its kiko-chain.json, else an old kiko_chain.py with a hand-added
    --no-auth means off, else on. None when dest has no install."""
    if not (dest / RECORD).is_file():
        return None
    try:
        auth = json.loads((dest / CHAIN_CONFIG).read_text(encoding="utf-8")).get("auth")
        if isinstance(auth, bool):
            return auth
    except (OSError, ValueError, AttributeError):
        pass
    try:
        return not _OLD_NO_AUTH.search((dest / _CHAIN).read_text(encoding="utf-8"))
    except OSError:
        return True


def chain_config(auth: bool) -> bytes:
    return (json.dumps({"auth": auth}, indent=2) + "\n").encode("utf-8")
