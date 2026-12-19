# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Parts of the kiko install target (tools/win/install.py): the private venv with kikolib and the auth mode.

kikolib comes from PyPI (KIKOLIB_SPEC) into <app>/venv; without network from a kikolib-*.whl next to install.py,
or exactly the wheel named by --kikolib-wheel. The wheel is fetched and proven in a staging venv BEFORE the old
install is removed, so an offline reinstall without a wheel changes nothing. The auth mode is kept in kiko-chain.json, which kiko_chain.py reads.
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
KIKOLIB_SPEC = "kikolib>=0.5.1,<0.6"  # 0.5.1 is the first published kikolib with ``logstore`` (0.4.0 and 0.5.0 were skipped, never published)
KIKOLIB_RANGE = ((0, 5, 1), (0, 6, 0))  # the same range as KIKOLIB_SPEC: lowest allowed, first not allowed


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")


PIP_COMMON = ("--disable-pip-version-check", "--no-input", "--no-cache-dir", "--isolated")
PYPI_ARGS = ["--retries", "1", "--timeout", "20"]  # a test points these at a dead index to play "offline"
_WHEEL_NAME = re.compile(r"^kikolib-(\d+\.\d+\.\d+)-[^-]+-[^-]+-[^-]+\.whl$")


def pip(vpy: Path, command: str, *args: str) -> subprocess.CompletedProcess:
    """pip in a private venv: --isolated and no PIP_* variables (no user config), no cache left behind."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("PIP_")}
    return subprocess.run([str(vpy), "-m", "pip", command, *PIP_COMMON, *args], env=env, capture_output=True,
                          text=True)


def pip_install(vpy: Path, *args: str) -> subprocess.CompletedProcess:
    """pip install, wheels only (no sdist build step runs code at install time)."""
    return pip(vpy, "install", "--only-binary", ":all:", *args)


def make_venv(venv: Path) -> Path:
    r = subprocess.run([sys.executable, "-m", "venv", str(venv)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("cannot create the private venv:\n" + (r.stdout + r.stderr)[-2000:])
    return venv_python(venv)


def version_in_range(version: str) -> bool:
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
    return bool(m) and KIKOLIB_RANGE[0] <= tuple(int(x) for x in m.groups()) < KIKOLIB_RANGE[1]


def wheel_version(whl: Path) -> str:
    """Version from a kikolib-<X.Y.Z>-<py>-<abi>-<platform>.whl file name; it must be in KIKOLIB_RANGE."""
    m = _WHEEL_NAME.match(whl.name)
    if not m:
        raise SystemExit(f"{whl.name}: not a kikolib wheel name (kikolib-<X.Y.Z>-*.whl)")
    if not version_in_range(m.group(1)):
        raise SystemExit(f"{whl.name}: kikolib {m.group(1)} is outside {KIKOLIB_SPEC}")
    return m.group(1)


def kikolib_sources() -> list:
    """(label, pip download arguments) to try in order: PyPI, then a kikolib-*.whl next to install.py."""
    sources = [("PyPI", [*PYPI_ARGS, KIKOLIB_SPEC])]
    if any(HERE.glob("kikolib-*.whl")):
        sources.append((f"local wheel ({HERE})", ["--no-index", "--find-links", str(HERE), KIKOLIB_SPEC]))
    return sources


def fetch_wheel(vpy: Path, into: Path) -> tuple:
    """Download the kikolib wheel into ``into`` from the first source that has one: (wheel path, label)."""
    errors = []
    for label, args in kikolib_sources():
        print(f"getting {KIKOLIB_SPEC} from {label} ...")
        r = pip(vpy, "download", "--no-deps", "--only-binary", ":all:", "-d", str(into), *args)
        found = sorted(into.glob("kikolib-*.whl"))
        if r.returncode == 0 and len(found) == 1:
            return found[0], label
        errors.append(f"{label}: " + (r.stdout + r.stderr).strip()[-800:])
    raise SystemExit("kikolib could not be fetched (no network? put a kikolib-*.whl next to install.py or pass "
                     "--kikolib-wheel); nothing was changed:\n" + "\n".join(errors))


_PROBE = ("import importlib.metadata as m, kikolib, sys\n"
          "sys.stdout.write(m.version('kikolib') + ' ' + kikolib.__version__)")


def install_wheel(vpy: Path, whl: Path, version: str) -> None:
    """Install exactly ``whl`` (offline) and check both the distribution metadata and kikolib.__version__: a
    foreign distribution that merely ships a ``kikolib`` module is refused."""
    r = pip_install(vpy, "--no-index", "--no-deps", str(whl))
    if r.returncode:
        raise SystemExit(f"pip could not install {whl.name}:\n" + (r.stdout + r.stderr)[-1500:])
    r = subprocess.run([str(vpy), "-I", "-c", _PROBE], capture_output=True, text=True)
    if r.returncode or r.stdout.split() != [version, version]:
        raise SystemExit(f"{whl.name}: the venv reports kikolib {r.stdout.strip() or 'not installed'} (distribution "
                         f"metadata, __version__); expected {version}\n{r.stderr.strip()[-800:]}")


_BUNDLE_PROBE = ("import sys\n"
                 "sys.path.insert(0, sys.argv[1])\n"
                 "import kikolib.logstore, kiko_runtime_lib.server\n")


def prove_bundle(work: Path, files: dict) -> None:
    """Before the old install is touched: import the kiko-lite bundle (``files``: the gathered ``kiko-lite/...`` entries)
    in the staging venv, against the kikolib that was just proven there. A bundle that needs a newer kikolib than the
    one it will get (for example ``logstore`` missing) is refused with nothing changed."""
    bundle = work / "bundle"
    for name, data in files.items():
        if name.startswith("kiko-lite/"):
            target = bundle / name[len("kiko-lite/"):]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    r = subprocess.run([str(venv_python(work / "venv")), "-I", "-c", _BUNDLE_PROBE, str(bundle)],
                       capture_output=True, text=True, cwd=str(work))
    if r.returncode:
        raise SystemExit("the kiko-lite bundle does not run on the kikolib that would be installed (needs "
                         f"{KIKOLIB_SPEC} with logstore); nothing was changed:\n" + (r.stdout + r.stderr)[-1500:])


def prepare_kikolib(wheel: Path | None, work: Path) -> dict:
    """Before the old install is touched: get the wheel and prove it in a staging venv under ``work``.
    Returns {wheel, version, source}; a failure exits with nothing changed."""
    vpy = make_venv(work / "venv")
    if wheel:
        if not wheel.is_file():
            raise SystemExit(f"--kikolib-wheel: no such file: {wheel}")
        whl, label = wheel, f"wheel {wheel.name}"
    else:
        (work / "wheels").mkdir(parents=True, exist_ok=True)
        whl, label = fetch_wheel(vpy, work / "wheels")
    version = wheel_version(whl)
    install_wheel(vpy, whl, version)
    return {"wheel": whl, "version": version, "source": label}


def install_kikolib_venv(venv: Path, prepared: dict) -> dict:
    """The app's own venv from the prepared (already proven) wheel, offline; returns the record entry."""
    print(f"installing kikolib {prepared['version']} ({prepared['source']}) into {venv} ...")
    install_wheel(make_venv(venv), prepared["wheel"], prepared["version"])
    return {"version": prepared["version"], "spec": KIKOLIB_SPEC, "source": prepared["source"]}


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
