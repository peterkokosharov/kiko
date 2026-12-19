# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Run every test suite that can run on this machine and write test-results.txt.

Usage (from anywhere):  python tools/run_tests.py [--no-venv] [--only NAME[,NAME]] [--out FILE]

The runner itself is stdlib only.  The pytest suites need pytest and friends (tests may use pip);
by default the runner creates <repo>/.venv and installs tools/requirements-test.txt there.
--no-venv uses the current interpreter instead (it must already have those packages).
Exit code 0 = no suite failed (suites that could not run here do not count as failures).
"""
import argparse
import datetime
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

NOT_RUN = "NOT RUN"

ROOT = Path(__file__).resolve().parents[1]

class Result:
    def __init__(self, name, command=""):
        self.name = name
        self.command = command
        self.passed = self.failed = self.skipped = 0
        self.status = "PASS"       # PASS | FAIL | NOT RUN
        self.note = ""
        self.tail = ""


SUITE_TIMEOUT = 600  # seconds per command; a suite that truly needs more passes timeout= explicitly
LONG_SUITE_TIMEOUT = 2400  # seconds; the slow suites (~14 min on the Windows runner)
TIMEOUT_RC = 124


def _text(x):
    return x.decode("utf-8", "replace") if isinstance(x, bytes) else (x or "")


def run(cmd, cwd=None, env=None, timeout=SUITE_TIMEOUT):
    """(returncode, output).  A command that outlives the timeout is killed and reported as rc 124 with its partial
    output and a "TIMEOUT after N s" line, so one hanging suite is red but the runner goes on."""
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired as e:
        return TIMEOUT_RC, (_text(e.stdout) + _text(e.stderr)
                            + "\nTIMEOUT after %s s: %s\n" % (timeout, " ".join(str(c) for c in cmd)))
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def show(cmd):
    return " ".join("python" if str(c) == sys.executable else str(c) for c in cmd)   # no machine paths in the report


def count(text, word):
    m = re.findall(r"(\d+) " + word, text)
    return int(m[-1]) if m else 0


def parse_junit(res, xml_path, out):
    """Fill res from a pytest --junitxml file; every error or failure counts as a failure."""
    import xml.etree.ElementTree as ET
    total = 0
    bad = []
    try:
        root = ET.parse(xml_path).getroot()
    except (OSError, ET.ParseError):
        res.status, res.note = "FAIL", "pytest wrote no result file (did it start?)"
        res.tail = "\n".join(out.strip().splitlines()[-25:])
        return
    for tc in root.iter("testcase"):
        total += 1
        node = tc.get("classname", "") + "::" + tc.get("name", "")
        kids = {k.tag: k for k in tc}
        if "skipped" in kids:
            res.skipped += 1
        elif "failure" in kids or "error" in kids:
            k = kids["failure"] if "failure" in kids else kids["error"]
            res.failed += 1
            bad.append("FAILED " + node + " - " + (k.get("message") or "")[:120].replace("\n", " "))
    res.passed = total - res.failed - res.skipped
    if res.failed or total == 0:
        res.status = "FAIL"
    if total == 0:
        res.note = "no tests were counted"
    more = ["... (%d more)" % (len(bad) - 40)] if len(bad) > 40 else []
    res.tail = "\n".join(bad[:40] + more)


def venv_python(use_venv):
    """Python that has pytest.  Returns (path, error text)."""
    if not use_venv:
        return sys.executable, ""
    venv = ROOT / ".venv"
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not py.exists():
        rc, out = run([sys.executable, "-m", "venv", str(venv)])
        if rc:
            return None, "cannot create .venv: " + out[-300:]
    req = ROOT / "tools" / "requirements-test.txt"
    rc, out = run([str(py), "-m", "pip", "install", "-q", "-r", str(req)])
    if rc:
        return None, "pip install failed (no network?): " + out[-300:]
    return str(py), ""


# ---- suites ----------------------------------------------------------------------------------

def suite_header():
    cmd = [sys.executable, "-I", "tools/check_ai_header.py"]
    r = Result("ai-header-check", show(cmd))
    rc, out = run(cmd, cwd=ROOT)
    r.passed, r.failed = (1, 0) if rc == 0 else (0, 1)
    r.status = "PASS" if rc == 0 else "FAIL"
    r.tail = out.strip()[-1500:]
    return r


def suite_unittest(name, folder, top=None, timeout=SUITE_TIMEOUT):
    cmd = [sys.executable, "-I", "-m", "unittest", "discover", "-s", folder] + (["-t", top] if top else [])
    r = Result(name, show(cmd))
    rc, out = run(cmd, cwd=ROOT, timeout=timeout)
    ran = int((re.findall(r"Ran (\d+) test", out) or ["0"])[-1])
    r.skipped = int((re.findall(r"skipped=(\d+)", out) or ["0"])[-1])
    bad = sum(int(x) for x in re.findall(r"(?:failures|errors)=(\d+)", out))
    r.failed = bad
    r.passed = max(ran - bad - r.skipped, 0)
    r.status = "PASS" if rc == 0 and ran > 0 else "FAIL"
    r.tail = "\n".join(out.strip().splitlines()[-25:])
    return r


def suite_tray_python(py):
    """tray/python is the Python package 'tray' (its tests do `from tray import winapp`): stage a copy under that name."""
    r = Result("tray-python (pytest)", "pytest tray/python/tests  (tray/python staged as package 'tray')")
    stage = Path(tempfile.mkdtemp(prefix="kiko_traytest_"))
    try:
        shutil.copytree(ROOT / "tray" / "python", stage / "tray",
                        ignore=shutil.ignore_patterns("__pycache__"))
        # the tray tests import the shared core (kiko_tray_core) that lives in tray/wincore
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(ROOT / "tray" / "wincore"))
        xml = stage / "r.xml"
        _, out = run([py, "-m", "pytest", "tray/tests", "-q", "-p", "no:cacheprovider", "--junitxml", str(xml)],
                      cwd=stage, env=env)
        parse_junit(r, xml, out)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return r


def suite_gateway(py):
    r = Result("gateway kiko_lite/kikolib/web/spy (pytest)",
               "cd gateway && PYTHONPATH=<repo>:<repo>/gateway pytest tests/kiko --continue-on-collection-errors")
    xml = Path(tempfile.mkdtemp(prefix="kiko_gwtest_")) / "r.xml"
    cmd = [py, "-m", "pytest", "tests/kiko", "-q", "-p", "no:cacheprovider", "--continue-on-collection-errors",
           "--junitxml", str(xml)]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(ROOT), str(ROOT / "gateway")]),
               PYTHONDONTWRITEBYTECODE="1")
    _, out = run(cmd, cwd=ROOT / "gateway", env=env, timeout=LONG_SUITE_TIMEOUT)
    parse_junit(r, xml, out)
    shutil.rmtree(xml.parent, ignore_errors=True)
    return r


WIN_SUITES = (  # the stdlib unittest suites of --only win: (name, folder[, top-level folder[, timeout s]])
    ("windows tools (unittest)", "tools/win/tests", None, LONG_SUITE_TIMEOUT),  # the slow one: needs more than 600 s
    ("test runner (unittest)", "tools/tests"),
    ("pkgkit (unittest)", "packaging/tests"),
    ("tk tray model (unittest)", "tray/tk/tests", "tray"),
    ("windows tray core (unittest)", "tray/wincore/tests", "tray/wincore"),
)
LITE_PYPI_NAME ="kiko-lite vs kikolib from PyPI (pytest)"
KIKOLIB_PYPI = "0.3.1"  # newest kikolib on PyPI; while it is older than gateway/kikolib the suite builds the local wheel
# pip output that means "PyPI could not be reached" (urllib3 / requests / socket errors seen offline and behind a
# broken proxy); any other pip failure of the pinned spec counts as FAIL
NET_ERROR = re.compile(r"NewConnectionError|Failed to establish a new connection|ConnectTimeout|ReadTimeout|"
                       r"ProxyError|getaddrinfo failed|Name or service not known|Temporary failure in name "
                       r"resolution|nodename nor servname|Network is unreachable|Connection refused|"
                       r"Max retries exceeded|SSLError|Could not fetch URL")


def _vt(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def repo_kikolib_version():
    text = (ROOT / "gateway" / "kikolib" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'^__version__ = "([^"]+)"', text, re.M)
    return m.group(1) if m else ""


def _venv_py(venv):
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _local_wheel(py, env, work, r):
    """Build the wheel of gateway/kikolib (its build backend also comes from PyPI: the same network need as the PyPI
    mode). Returns the wheel path, or None after setting r (NOT RUN without network, FAIL otherwise)."""
    wheels = work / "wheel"
    rc, out = run([py, "-m", "pip", "wheel", "-q", "--disable-pip-version-check", "--no-deps", "--retries", "1",
                   "--timeout", "20", "-w", str(wheels), str(ROOT / "gateway" / "kikolib")], env=env)
    found = sorted(wheels.glob("kikolib-*.whl")) if rc == 0 else []
    if found:
        return str(found[0])
    if NET_ERROR.search(out):
        r.status, r.note = NOT_RUN, "PyPI not reachable (no network?): " + out.strip()[-300:]
    else:
        r.status, r.failed, r.tail = "FAIL", 1, "building the kikolib wheel failed: " + out.strip()[-1500:]
    return None


def suite_lite_pypi():
    """The kiko-lite tests of the bundle zip (git HEAD, its kikolib/ removed) against kikolib KIKOLIB_PYPI from PyPI
    in a throwaway venv, as the Windows install runs it. NOT RUN when PyPI cannot be reached."""
    # While the pinned PyPI version is older than the kikolib in this repo (new version not published yet), the suite
    # tests against the wheel built from gateway/kikolib instead; the report says so. After the upload KIKOLIB_PYPI
    # moves to the new version and the suite is back to the real PyPI package.
    repo_ver = repo_kikolib_version()
    local = bool(repo_ver) and _vt(KIKOLIB_PYPI) < _vt(repo_ver)
    want = repo_ver if local else KIKOLIB_PYPI
    what = ("kikolib %s built from gateway/kikolib (LOCAL WHEEL, not on PyPI yet)" % want if local
            else "kikolib==%s from PyPI" % want)
    r = Result(LITE_PYPI_NAME, "bundle zip without kikolib/ + temp venv with %s and pytest; pytest tests/kiko" % what)
    work = Path(tempfile.mkdtemp(prefix="kiko_litepypi_"))
    try:
        sys.path.insert(0, str(ROOT / "gateway" / "tools"))
        import kiko_lite_bundle as kb
        try:
            zpath = kb.build(work / "zip")
        except kb.BundleError as e:
            r.status, r.note = NOT_RUN, "bundle not built: " + str(e).splitlines()[0]
            return r
        stage = work / "stage"
        with zipfile.ZipFile(zpath) as z:
            z.extractall(stage)
        shutil.rmtree(stage / "kikolib")
        rc, out = run([sys.executable, "-m", "venv", str(work / "venv")])
        if rc:
            r.status, r.note = NOT_RUN, "cannot create a venv: " + out[-300:]
            return r
        py = str(_venv_py(work / "venv"))
        env = {k: v for k, v in os.environ.items() if not k.startswith("PIP_")}
        spec = _local_wheel(py, env, work, r) if local else "kikolib==" + want
        if spec is None:
            return r
        rc, out = run([py, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-cache-dir",
                       "--retries", "1", "--timeout", "20", spec, "pytest>=8,<10"], env=env)
        if rc and NET_ERROR.search(out):
            r.status, r.note = NOT_RUN, "PyPI not reachable (no network?): " + out.strip()[-300:]
            return r
        if rc:  # PyPI answered, but the pinned spec did not install: that is a real failure
            r.status, r.failed, r.tail = "FAIL", 1, "pip install of the pinned spec failed: " + out.strip()[-1500:]
            return r
        rc, out = run([py, "-I", "-c", "import kikolib, sys; sys.stdout.write(kikolib.__version__)"])
        if rc or out.strip() != want:
            r.status, r.failed, r.tail = "FAIL", 1, "kikolib in the venv: " + out.strip()[-500:]
            return r
        xml = work / "r.xml"
        env = dict(os.environ, PYTHONPATH=str(stage), PYTHONDONTWRITEBYTECODE="1")
        _, out = run([py, "-m", "pytest", "tests/kiko", "-q", "-p", "no:cacheprovider", "--junitxml", str(xml)],
                     cwd=stage, env=env, timeout=LONG_SUITE_TIMEOUT)
        parse_junit(r, xml, out)
        if local:
            r.note = ("kikolib %s from a LOCAL WHEEL built from gateway/kikolib (the pinned PyPI version %s is older); "
                      "kiko-lite and its tests from git HEAD" % (want, KIKOLIB_PYPI))
        else:
            r.note = "kikolib %s from PyPI; kiko-lite and its tests from git HEAD" % want
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return r


def parse_ctest(out):
    """(passed, failed) from the ctest summary line, or None when there is none.  Forms seen:
    "100% tests passed, 0 tests failed out of 7" (older ctest, Linux/Windows),
    "100% tests passed out of 7" and "86% tests passed, 1 tests failed out of 7" (CTest 4.x / mixed)."""
    m = re.search(r"(\d+)% tests passed(?:, (\d+) tests? failed)? out of (\d+)", out)  # NOSONAR local ctest output  # NOSONAR local ctest output
    if not m:
        return None
    total = int(m.group(3))
    failed = int(m.group(2)) if m.group(2) is not None else round(total * (100 - int(m.group(1))) / 100)
    return total - failed, failed


def suite_ctest():
    r = Result("tray C core (ctest)", "cmake -S tray -B <tmp> -DKT_BUILD_GUI=OFF && cmake --build && ctest")
    cmake, ctest = shutil.which("cmake"), shutil.which("ctest")
    if not cmake or not ctest:
        r.status, r.note = NOT_RUN, "cmake/ctest not installed"
        return r
    build = Path(tempfile.mkdtemp(prefix="kiko_ctest_"))
    try:
        rc, out = run([cmake, "-S", str(ROOT / "tray"), "-B", str(build), "-DKT_BUILD_GUI=OFF",
                       "-DKT_FETCH_CJSON=OFF"])
        if rc:
            if "No CMAKE_C_COMPILER" in out or "No CMAKE_CXX_COMPILER" in out:
                r.status, r.note = NOT_RUN, "no C compiler found"
            else:
                r.status, r.tail = "FAIL", out[-1500:]
                r.failed = 1
            return r
        rc, out = run([cmake, "--build", str(build), "--config", "Release"])
        if rc:
            r.status, r.failed, r.tail = "FAIL", 1, out[-1500:]
            return r
        rc, out = run([ctest, "--test-dir", str(build), "-C", "Release", "--output-on-failure"])
        counts = parse_ctest(out)
        if counts:
            r.passed, r.failed = counts
        r.status = "PASS" if rc == 0 and r.passed and not r.failed else "FAIL"
        r.tail = "\n".join(out.strip().splitlines()[-25:])
    finally:
        shutil.rmtree(build, ignore_errors=True)
    return r


# ---- main ------------------------------------------------------------------------------------

def git_commit():
    try:
        rc, out = run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"])
        dirty = run(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"])[1].strip()
        if rc:
            return "unknown"
        return out.strip() + (" (+uncommitted changes)" if dirty else "")
    except OSError:
        return "unknown"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--no-venv", action="store_true", help="use the current interpreter for the pytest suites")
    ap.add_argument("--only", help="comma separated: header,win,tray-python,gateway,lite-pypi,ctest")
    ap.add_argument("--out", default=str(ROOT / "test-results.txt"))
    a = ap.parse_args()
    only = set(a.only.split(",")) if a.only else None

    def want(n):
        return only is None or n in only

    results = []
    if want("header"):
        results.append(suite_header())
    if want("win"):
        results += [suite_unittest(*args) for args in WIN_SUITES]
    if want("tray-python") or want("gateway"):
        py, err = venv_python(not a.no_venv)
        for key, fn, nm in (("tray-python", suite_tray_python, "tray-python (pytest)"),
                            ("gateway", suite_gateway, "gateway kiko_lite/kikolib/web/spy (pytest)")):
            if not want(key):
                continue
            if py is None:
                r = Result(nm)
                r.status, r.note = NOT_RUN, err
                results.append(r)
            else:
                results.append(fn(py))
    if want("lite-pypi"):
        results.append(suite_lite_pypi())
    if want("ctest"):
        results.append(suite_ctest())

    ran = [r for r in results if r.status != NOT_RUN]
    overall = "PASS" if ran and all(r.status == "PASS" for r in ran) else "FAIL"
    lines = [
        "kiko test results",
        "date (UTC): " + datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "git commit: " + git_commit(),
        "os: %s %s (%s), python %s" % (platform.system(), platform.release(), platform.machine(),
                                       platform.python_version()),
        "",
    ]
    for r in results:
        if r.status == NOT_RUN:
            lines.append("not run here: %s: %s" % (r.name, r.note))
            continue
        lines += ["suite: " + r.name, "  command: " + r.command,
                  "  passed: %d  failed: %d  skipped: %d  -> %s"
                  % (r.passed, r.failed, r.skipped, r.status)]
        if r.note:
            lines.append("  note: " + r.note)
    lines += ["", "OVERALL: " + overall]
    text = "\n".join(lines) + "\n"
    Path(a.out).write_text(text, encoding="utf-8", newline="\n")
    print(text)
    for r in ran:
        if r.status == "FAIL":
            print("---- %s: last output ----\n%s\n" % (r.name, r.tail))
    return 0 if overall == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
