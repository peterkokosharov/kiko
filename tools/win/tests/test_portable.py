# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Claude Sonnet 5.5, claude-opus-5-5
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Run: python -I -m unittest discover -s tools/win/tests -t tools/win  (or run this file directly)."""
import base64
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

WIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WIN))
import install  # noqa: E402
import kiko_chain  # noqa: E402
import kiko_target  # noqa: E402
import portable  # noqa: E402
import uninstall  # noqa: E402
import winlnk  # noqa: E402


def tree(p: Path):
    return sorted(str(x.relative_to(p)) for x in p.rglob("*")) if p.exists() else []


class InstallKikolib(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.dest = self.tmp / "apps" / "kikolib"
        self.env = dict(os.environ, APPDATA=str(self.tmp / "appdata"))

    def tearDown(self):
        self._td.cleanup()

    def run_py(self, script, *args):
        return subprocess.run([sys.executable, "-I", str(script), *args], capture_output=True,
                              text=True, env=self.env)

    def install(self):
        r = self.run_py(WIN / "install.py", "kikolib", "--dest", str(self.dest))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def test_install_record_uninstall(self):
        self.install()
        rec = json.loads((self.dest / "install-record.json").read_text(encoding="utf-8"))
        self.assertEqual(rec["app"], "kikolib")
        self.assertEqual(set(rec["source"]), {"repo", "commit"})
        self.assertEqual(len(rec["source"]["commit"]), 40)
        for e in rec["created"]:
            self.assertFalse(Path(e["path"]).is_absolute())
            self.assertIn(e["kind"], ("file", "dir", "shortcut"))
        self.assertTrue((self.dest / "uninstall.py").is_file())
        self.assertEqual(portable.verify(self.dest), [])
        r = self.run_py(self.dest / "uninstall.py")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(self.dest.exists(), tree(self.dest))

    def test_reinstall_keeps_data_and_purge_removes(self):
        self.install()
        (self.dest / "data").mkdir()
        (self.dest / "data" / "x.db").write_text("keep")
        self.install()  # upgrade path
        self.assertTrue((self.dest / "data" / "x.db").is_file())
        self.run_py(self.dest / "uninstall.py")
        self.assertEqual(tree(self.dest), ["data", os.path.join("data", "x.db")])
        self.install()
        self.assertEqual(self.run_py(self.dest / "uninstall.py", "--purge").returncode, 0)
        self.assertFalse(self.dest.exists())

    def test_modified_file_kept(self):
        self.install()
        changed = self.dest / "kikolib" / "config.py"
        changed.write_text("# edited by user\n")
        r = self.run_py(self.dest / "uninstall.py")
        self.assertEqual(r.returncode, 1)
        self.assertIn("KEPT (modified): kikolib/config.py", r.stdout)
        self.assertTrue(changed.is_file())
        self.assertTrue((self.dest / "install-record.json").is_file())  # still re-runnable
        self.assertFalse((self.dest / "kikolib" / "http.py").exists())  # the rest is gone

    def test_shortcut_removed_first(self):
        self.install()
        rel = "Microsoft/Windows/Start Menu/Programs/apps/t.lnk"
        sc = Path(self.env["APPDATA"]) / rel
        sc.parent.mkdir(parents=True)
        sc.write_text("x")
        recp = self.dest / "install-record.json"
        rec = json.loads(recp.read_text(encoding="utf-8"))
        rec["created"].append({"path": rel, "kind": "shortcut", "sha256": ""})
        recp.write_text(json.dumps(rec), encoding="utf-8")
        self.assertEqual(self.run_py(self.dest / "uninstall.py").returncode, 0)
        self.assertFalse(sc.exists())
        self.assertFalse(sc.parent.exists())  # empty apps folder removed too

    def test_reinstall_with_modified_file_aborts_intact(self):
        self.install()
        changed = self.dest / "kikolib" / "config.py"
        changed.write_text("# edited by user\n")
        before = tree(self.dest)
        r = self.run_py(WIN / "install.py", "kikolib", "--dest", str(self.dest))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("nothing touched", r.stdout)
        self.assertEqual(tree(self.dest), before)  # nothing removed, nothing added
        self.assertEqual(changed.read_text(), "# edited by user\n")

    def test_reinstall_with_bad_dir_or_shortcut_entry_aborts_intact(self):
        self.install()
        recp = self.dest / "install-record.json"
        rec = json.loads(recp.read_text(encoding="utf-8"))
        rec["created"] += [{"path": "../evil", "kind": "dir", "sha256": ""},
                           {"path": "../../x.lnk", "kind": "shortcut", "sha256": ""}]
        recp.write_text(json.dumps(rec), encoding="utf-8")
        before, rec_before = tree(self.dest), recp.read_bytes()
        r = self.run_py(WIN / "install.py", "kikolib", "--dest", str(self.dest))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("nothing touched", r.stdout)
        self.assertEqual(r.stdout.count("unsafe path"), 2, r.stdout)
        self.assertEqual(tree(self.dest), before)
        self.assertEqual(recp.read_bytes(), rec_before)

    def test_refuses_unrecorded_folder(self):
        self.dest.mkdir(parents=True)
        (self.dest / "mine.txt").write_text("x")
        r = self.run_py(WIN / "install.py", "kikolib", "--dest", str(self.dest))
        self.assertEqual(r.returncode, 1)
        self.assertTrue((self.dest / "mine.txt").is_file())


REPO = WIN.parents[1]


def build_wheel(out: Path, version: str | None = None, module_version: str | None = None,
                omit: tuple = ()) -> Path:
    """A small kikolib wheel from gateway/kikolib (stdlib zipfile, no build tools, no network). ``version`` sets the
    file name and the distribution metadata, ``module_version`` kikolib.__version__ (default: both = version, or
    the real version). ``omit``: names of subpackages left out (an old kikolib without ``logstore``)."""
    src = REPO / "gateway" / "kikolib"
    real = re.search(r'__version__\s*=\s*"([^"]+)"', (src / "__init__.py").read_text(encoding="utf-8")).group(1)
    ver = version or real
    mver = module_version or ver
    files = {}
    for p in sorted(src.rglob("*.py")):
        rel = p.relative_to(src)
        if "__pycache__" in rel.parts or rel.parts[0] in omit:
            continue
        data = p.read_bytes()
        if rel.as_posix() == "__init__.py":
            data = data.replace(f'"{real}"'.encode(), f'"{mver}"'.encode())
        files[f"kikolib/{rel.as_posix()}"] = data
    info = f"kikolib-{ver}.dist-info"
    files[f"{info}/METADATA"] = f"Metadata-Version: 2.1\nName: kikolib\nVersion: {ver}\n".encode()
    files[f"{info}/WHEEL"] = b"Wheel-Version: 1.0\nGenerator: kiko-test\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    record = []
    for name, data in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        record.append(f"{name},sha256={digest},{len(data)}")
    record.append(f"{info}/RECORD,,")
    files[f"{info}/RECORD"] = ("\n".join(record) + "\n").encode()
    out.mkdir(parents=True, exist_ok=True)
    whl = out / f"kikolib-{ver}-py3-none-any.whl"
    with zipfile.ZipFile(whl, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return whl


class InstallKiko(unittest.TestCase):
    """The kiko target, offline: kikolib comes from a wheel built from gateway/kikolib (--kikolib-wheel)."""

    @classmethod
    def setUpClass(cls):
        cls._wtd = tempfile.TemporaryDirectory()
        cls.wheel = build_wheel(Path(cls._wtd.name))

    @classmethod
    def tearDownClass(cls):
        cls._wtd.cleanup()

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.apps = self.tmp / "apps"
        self.dest = self.apps / "kiko"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("PIP_")}
        self.env["APPDATA"] = str(self.tmp / "appdata")
        self.rex = self.tmp / "rex"  # fake rex repo: only the two files the installer copies
        (self.rex / "scripts").mkdir(parents=True)
        (self.rex / "runtimelib").mkdir()
        (self.rex / "scripts" / "claude_cli_gateway.py").write_text("# fake gateway\n")
        (self.rex / "runtimelib" / "procutil.py").write_text("# fake procutil\n")
        g = ["git", "-C", str(self.rex), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run([*g, "init", "-q"], check=True)
        subprocess.run([*g, "add", "."], check=True)
        subprocess.run([*g, "commit", "-q", "-m", "x"], check=True)
        # a working-tree edit must not leak: the installer reads git HEAD
        (self.rex / "scripts" / "claude_cli_gateway.py").write_text("# edited, uncommitted\n")

    def tearDown(self):
        self._td.cleanup()

    def run_py(self, script, *args):
        return subprocess.run([sys.executable, "-I", str(script), *args], capture_output=True,
                              text=True, env=self.env)

    def install(self, *extra, rex=None, wheel=None):
        r = self.run_py(WIN / "install.py", "kiko", "--dest", str(self.dest), "--rex-src", str(rex or self.rex),
                        "--kikolib-wheel", str(wheel or self.wheel), *extra)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def record(self):
        return json.loads((self.dest / "install-record.json").read_text(encoding="utf-8"))

    def auth(self):
        return json.loads((self.dest / "kiko-chain.json").read_text(encoding="utf-8"))["auth"]

    def test_install_layout_venv_data_uninstall(self):
        self.install()
        d = self.dest
        self.assertFalse((self.apps / "kikolib").exists())  # no separate kikolib install any more
        self.assertTrue((d / "kiko-lite" / "kiko_lite" / "cli.py").is_file())
        self.assertFalse((d / "kiko-lite" / "kikolib").exists())  # kikolib lives in the venv
        self.assertEqual((d / "gateway" / "scripts" / "claude_cli_gateway.py").read_text(), "# fake gateway\n")
        self.assertTrue((d / "gateway" / "runtimelib" / "procutil.py").is_file())
        self.assertTrue((d / "kiko_chain.py").is_file())
        cmd = (d / "kiko-chain.cmd").read_text()
        self.assertIn(f'"{sys.executable}" -I', cmd)  # absolute Python
        self.assertEqual(portable.verify(d), [])
        rec = self.record()
        self.assertEqual(rec["app"], "kiko")
        self.assertEqual(rec["kikolib"]["source"], f"wheel {self.wheel.name}")
        self.assertEqual(rec["kikolib"]["spec"], install.KIKOLIB_SPEC)
        self.assertTrue(install.version_in_range(rec["kikolib"]["version"]))
        self.assertIn({"path": "venv", "kind": "tree", "sha256": ""}, rec["created"])
        self.assertIn("kiko-chain.json", [e["path"] for e in rec["created"]])
        self.assertTrue(self.auth())  # a new install without an option: auth on
        self.assertFalse([e for e in rec["created"] if e["path"].startswith("data")])
        vpy = install.venv_python(d / "venv")
        self.assertTrue(vpy.is_file())
        # data: random tokens and a database with the three Anthropic models only
        for n in ("gwtoken", "masterkey"):
            self.assertGreaterEqual(len((d / "data" / n).read_text().strip()), 32)
        self.assertTrue((d / "data" / "kiko.db").is_file())
        env = dict(self.env, PYTHONPATH=str(d / "kiko-lite"),  # kikolib only from the venv
                   KIKO_CONFIG_DIR=str(d / "data"), KIKO_DB_PATH=str(d / "data" / "kiko.db"))
        r = subprocess.run([str(vpy), "-P", "-m", "kiko_lite", "list-models"], env=env, cwd=str(d / "data"),
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for m in ("haiku", "sonnet", "opus"):
            self.assertIn(m, r.stdout)
        self.assertNotIn("gemini", r.stdout.lower())
        r = subprocess.run([str(vpy), "-I", "-c", "import kikolib; print(kikolib.__file__)"],
                           capture_output=True, text=True)
        self.assertIn(str(d / "venv"), r.stdout)
        self.assertEqual(portable.verify(d), [])  # reading did not add files
        # reinstall keeps the secrets
        tok = (d / "data" / "gwtoken").read_text()
        self.install()
        self.assertEqual((d / "data" / "gwtoken").read_text(), tok)
        self.assertEqual(self.run_py(d / "uninstall.py").returncode, 0)
        self.assertEqual(sorted(p.name for p in d.iterdir()), ["data"])  # the venv is gone too
        self.install()
        self.assertEqual(self.run_py(d / "uninstall.py", "--purge").returncode, 0)
        self.assertFalse(d.exists())

    def test_auth_option_stored_and_kept_on_reinstall(self):
        r = self.install("--no-auth")
        self.assertIn("auth: off", r.stdout)
        self.assertFalse(self.auth())
        self.install()  # neither option: the old mode stays
        self.assertFalse(self.auth())
        self.install("--auth")
        self.assertTrue(self.auth())
        self.install()
        self.assertTrue(self.auth())
        self.assertEqual(portable.verify(self.dest), [])
        r = self.run_py(WIN / "install.py", "kiko", "--dest", str(self.dest), "--auth", "--no-auth")
        self.assertEqual(r.returncode, 2)  # not both

    def test_kikolib_out_of_range_refused_nothing_touched(self):
        wheel = build_wheel(self.tmp / "old", "0.3.0")
        r = self.run_py(WIN / "install.py", "kiko", "--dest", str(self.dest), "--rex-src", str(self.rex),
                        "--kikolib-wheel", str(wheel))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("kikolib 0.3.0 is outside", r.stdout + r.stderr)
        self.assertFalse(self.dest.exists())

    def test_a_kikolib_without_logstore_is_refused_before_anything_changes(self):
        """The bundle is imported in the staging venv against the proven kikolib: an old kikolib that has no logstore
        (but a version in range) cannot be paired with this kiko, and the old install stays as it was."""
        self.install()
        before = (self.dest / "install-record.json").read_bytes()
        old = build_wheel(self.tmp / "nolog", omit=("logstore",))
        r = self.run_py(WIN / "install.py", "kiko", "--dest", str(self.dest), "--rex-src", str(self.rex),
                        "--kikolib-wheel", str(old))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("does not run on the kikolib", r.stdout + r.stderr)
        self.assertIn("nothing was changed", r.stdout + r.stderr)
        self.assertEqual((self.dest / "install-record.json").read_bytes(), before)
        self.assertEqual(portable.verify(self.dest), [])

    def test_missing_wheel_fails_clean(self):
        r = self.run_py(WIN / "install.py", "kiko", "--dest", str(self.dest), "--rex-src", str(self.rex),
                        "--kikolib-wheel", str(self.tmp / "nope.whl"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no such file", r.stdout + r.stderr)
        self.assertFalse(self.dest.exists())

    def offline(self, here: Path):
        """PyPI unreachable (a dead local index) and ``here`` as the folder of install.py (local wheels)."""
        return contextlib.ExitStack(), [
            mock.patch.object(kiko_target, "PYPI_ARGS",
                              ["--index-url", "http://127.0.0.1:9/simple/", "--retries", "0", "--timeout", "2"]),
            mock.patch.object(kiko_target, "HERE", here)]

    def main_offline(self, here: Path, *args):
        stack, patches = self.offline(here)
        with stack, contextlib.redirect_stdout(io.StringIO()) as out:
            for p in patches:
                stack.enter_context(p)
            try:
                rc = install.main(["kiko", "--dest", str(self.dest), "--rex-src", str(self.rex), *args])
            except SystemExit as e:
                rc = e.code
        return rc, out.getvalue()

    def test_offline_reinstall_without_wheel_keeps_old_install(self):
        self.install("--no-auth")
        before = (self.dest / "install-record.json").read_bytes()
        empty = self.tmp / "nowheels"
        empty.mkdir()
        rc, _ = self.main_offline(empty)
        self.assertIn("nothing was changed", str(rc))
        self.assertEqual((self.dest / "install-record.json").read_bytes(), before)  # old install untouched
        self.assertEqual(portable.verify(self.dest), [])
        self.assertFalse(self.auth())
        env = dict(self.env, PYTHONPATH=str(self.dest / "kiko-lite"), KIKO_CONFIG_DIR=str(self.dest / "data"),
                   KIKO_DB_PATH=str(self.dest / "data" / "kiko.db"))
        r = subprocess.run([str(install.venv_python(self.dest / "venv")), "-P", "-m", "kiko_lite", "list-models"],
                           env=env, cwd=str(self.dest / "data"), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)  # and it still runs
        self.assertIn("sonnet", r.stdout)

    def test_reinstall_with_missing_rex_keeps_old_install(self):
        """rex files and the bundle are read before the old install is removed, like kikolib."""
        self.install()
        before = (self.dest / "install-record.json").read_bytes()
        r = self.run_py(WIN / "install.py", "kiko", "--dest", str(self.dest), "--rex-src", str(self.tmp / "nope"),
                        "--kikolib-wheel", str(self.wheel))
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual((self.dest / "install-record.json").read_bytes(), before)
        self.assertEqual(portable.verify(self.dest), [])

    def test_pypi_down_falls_back_to_local_wheel(self):
        here = self.tmp / "here"
        here.mkdir()
        shutil.copy(self.wheel, here / self.wheel.name)
        rc, out = self.main_offline(here)
        self.assertEqual(rc, 0, out)
        self.assertIn("from PyPI", out)
        self.assertEqual(self.record()["kikolib"]["source"], f"local wheel ({here})")
        self.assertEqual(portable.verify(self.dest), [])

    def test_reinstall_over_pre_venv_install(self):
        """A real install made by the installer of 756f74c^ (apps/kikolib + ../kikolib chain), hand-edited to
        --no-auth like the live one, is replaced: no-auth kept, venv added, data and apps/kikolib kept."""
        try:
            have = subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", "756f74c^"], capture_output=True).returncode
        except OSError:  # no git on PATH
            have = 1
        if have != 0:  # shallow CI checkout (fetch-depth 1) or no git: the old installer is not reachable
            self.skipTest("commit 756f74c^ is not in this checkout (shallow clone); needs full git history")
        old = self.tmp / "oldwin"
        old.mkdir()
        for n in ("install.py", "portable.py", "uninstall.py", "kiko_chain.py", "winlnk.py"):
            data = subprocess.run(["git", "-C", str(REPO), "show", f"756f74c^:tools/win/{n}"],
                                  capture_output=True, check=True).stdout
            (old / n).write_bytes(data)
        (old / "run_old.py").write_text(
            "import sys\nfrom pathlib import Path\n"
            f"sys.path.insert(0, {str(old)!r})\nimport install\n"
            f"install.REPO = Path({str(REPO)!r})\nsys.exit(install.main(sys.argv[1:]))\n", encoding="utf-8")
        for args in (["kikolib", "--dest", str(self.apps / "kikolib")],
                     ["kiko", "--dest", str(self.dest), "--rex-src", str(self.rex)]):
            r = self.run_py(old / "run_old.py", *args)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse((self.dest / "venv").exists())
        chain = self.dest / "kiko_chain.py"
        text = chain.read_text(encoding="utf-8")
        line = 'kiko_cmd("serve", "--host", HOST, "--port", str(KIKO_PORT))'
        self.assertIn(line, text)
        chain.write_text(text.replace(line, line[:-1] + ', "--no-auth")'), encoding="utf-8")
        rec = self.record()  # the live deploy updated the record hash the same way
        for e in rec["created"]:
            if e["path"] == "kiko_chain.py":
                e["sha256"] = portable.sha256_bytes(chain.read_bytes())
        (self.dest / "install-record.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
        self.assertEqual(portable.verify(self.dest), [])
        tok = (self.dest / "data" / "masterkey").read_text()
        r = self.install()
        self.assertIn("auth: off", r.stdout)
        self.assertFalse(self.auth())
        self.assertTrue(install.venv_python(self.dest / "venv").is_file())
        self.assertIn("kikolib", self.record())
        self.assertEqual((self.dest / "data" / "masterkey").read_text(), tok)
        self.assertEqual(portable.verify(self.dest), [])
        self.assertEqual(portable.verify(self.apps / "kikolib"), [])  # the old kikolib is left alone

    def test_foreign_or_mismatched_wheel_refused_before_anything(self):
        work = self.tmp / "work"
        cases = ((build_wheel(self.tmp / "a", "0.5.1", "0.5.9"), "expected 0.5.1"),  # __version__ differs
                 (self.tmp / "b" / "notkikolib-0.5.1-py3-none-any.whl", "not a kikolib wheel name"))
        cases[1][0].parent.mkdir()
        shutil.copy(self.wheel, cases[1][0])
        for i, (whl, msg) in enumerate(cases):
            with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
                kiko_target.prepare_kikolib(whl, work / str(i))
            self.assertIn(msg, str(cm.exception))

    def test_foreign_distribution_with_kikolib_module_refused(self):
        """A wheel named like kikolib whose distribution metadata is another project's: refused."""
        whl = build_wheel(self.tmp / "f", "0.5.1")
        foreign = self.tmp / "g" / whl.name
        foreign.parent.mkdir()
        with zipfile.ZipFile(whl) as zin, zipfile.ZipFile(foreign, "w") as zout:
            for item in zin.infolist():
                data = zin.read(item)
                name = item.filename.replace("kikolib-0.5.1.dist-info", "other-0.5.1.dist-info")
                if name.endswith("/METADATA"):
                    data = data.replace(b"Name: kikolib", b"Name: other")
                if name.endswith("/RECORD"):
                    data = data.replace(b"kikolib-0.5.1.dist-info", b"other-0.5.1.dist-info")
                zout.writestr(name, data)
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
            kiko_target.prepare_kikolib(foreign, self.tmp / "w")
        self.assertRegex(str(cm.exception), "pip could not install|expected 0.3.2")

    def test_procutil_from_the_new_rex_layout(self):
        """rex moved procutil to ai_runtime_rex/core/; the install keeps it at gateway/runtimelib/procutil.py."""
        g = ["git", "-C", str(self.rex), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        (self.rex / "ai_runtime_rex" / "core").mkdir(parents=True)
        subprocess.run([*g, "mv", "runtimelib/procutil.py", "ai_runtime_rex/core/procutil.py"], check=True)
        (self.rex / "ai_runtime_rex" / "core" / "procutil.py").write_text("# new layout procutil\n")
        subprocess.run([*g, "commit", "-q", "-am", "move"], check=True)
        self.install()
        got = (self.dest / "gateway" / "runtimelib" / "procutil.py").read_text()
        self.assertEqual(got, "# new layout procutil\n")
        self.assertFalse((self.dest / "gateway" / "scripts" / "cgw").exists())  # old rex: no cgw package

    def add_cgw(self):
        g = ["git", "-C", str(self.rex), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        (self.rex / "scripts" / "cgw").mkdir()
        (self.rex / "scripts" / "cgw" / "__init__.py").write_text("# pkg\n")
        (self.rex / "scripts" / "cgw" / "server.py").write_text("# server\n")
        (self.rex / "scripts" / "cgw" / "notes.txt").write_text("not python\n")
        subprocess.run([*g, "add", "."], check=True)
        subprocess.run([*g, "commit", "-q", "-m", "cgw"], check=True)
        (self.rex / "scripts" / "cgw" / "server.py").write_text("# edited, uncommitted\n")

    def test_cgw_package_copied_recorded_verified_removed(self):
        self.add_cgw()
        self.install()
        d = self.dest / "gateway" / "scripts" / "cgw"
        self.assertEqual(sorted(p.name for p in d.iterdir()), ["__init__.py", "server.py"])
        self.assertEqual((d / "server.py").read_bytes(), b"# server\n")  # git HEAD, not the working tree
        paths = [e["path"].replace("\\", "/") for e in self.record()["created"]]
        self.assertIn("gateway/scripts/cgw/server.py", paths)
        self.assertEqual(portable.verify(self.dest), [])
        (d / "server.py").write_text("tampered\n")
        self.assertTrue(portable.verify(self.dest))  # the hash check covers cgw files
        r = self.run_py(WIN / "install.py", "kiko", "--dest", str(self.dest), "--rex-src", str(self.rex),
                        "--kikolib-wheel", str(self.wheel))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)  # reinstall refuses over a changed file
        self.assertIn("gateway/scripts/cgw/server.py", r.stdout + r.stderr)
        (d / "server.py").write_bytes(b"# server\n")
        self.assertEqual(portable.verify(self.dest), [])
        self.assertEqual(self.run_py(self.dest / "uninstall.py").returncode, 0)
        self.assertFalse((self.dest / "gateway").exists())

    @unittest.skipUnless((Path("C:/private/rex") / "scripts" / "cgw").is_dir() or
                         (Path.home() / "rex" / "scripts" / "cgw").is_dir(), "rex with scripts/cgw not present")
    def test_installed_gateway_help_from_real_rex(self):
        """The installed layout runs `python -I gateway/scripts/claude_cli_gateway.py --help` (rex at the split)."""
        rex = Path("C:/private/rex")
        if not (rex / "scripts" / "cgw").is_dir():
            rex = Path.home() / "rex"
        self.install(rex=rex)
        self.assertTrue((self.dest / "gateway" / "scripts" / "cgw" / "__init__.py").is_file())
        r = self.run_py(self.dest / "gateway" / "scripts" / "claude_cli_gateway.py", "--help")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("--port", r.stdout)
        self.assertEqual(portable.verify(self.dest), [])

    def test_missing_rex_file_fails_clean(self):
        r = self.run_py(WIN / "install.py", "kiko", "--dest", str(self.dest), "--rex-src", str(self.tmp / "nope"),
                        "--kikolib-wheel", str(self.wheel))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(self.dest.exists())


class KikoInstallParts(unittest.TestCase):
    """Fast checks of the kiko target's helpers (no venv, no install)."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_version_range_matches_spec(self):
        self.assertEqual(install.KIKOLIB_SPEC, "kikolib>=0.5.1,<0.6")
        for v, ok in (("0.5.1", True), ("0.5.15", True), ("0.5.0", False), ("0.4.0", False), ("0.3.9", False),
                      ("0.6.0", False), ("0.2.9", False), ("1.0.0", False), ("", False), ("x", False)):
            self.assertEqual(install.version_in_range(v), ok, v)

    def test_sources_order(self):
        whl = self.tmp / "kikolib-0.5.1-py3-none-any.whl"
        with mock.patch.object(kiko_target, "HERE", self.tmp):
            self.assertEqual([s[0] for s in kiko_target.kikolib_sources()], ["PyPI"])
            whl.write_bytes(b"")
            labels = [s[0] for s in kiko_target.kikolib_sources()]
            self.assertEqual(labels, ["PyPI", f"local wheel ({self.tmp})"])  # offline fallback after PyPI
            self.assertIn(install.KIKOLIB_SPEC, kiko_target.kikolib_sources()[1][1])

    def test_wheel_name_checked(self):
        for name, ver in (("kikolib-0.5.1-py3-none-any.whl", "0.5.1"), ("kikolib-0.5.12-py3-none-any.whl", "0.5.12")):
            self.assertEqual(kiko_target.wheel_version(Path(name)), ver)
        for name in ("kikolib-0.6.0-py3-none-any.whl", "kikolib-0.5.0-py3-none-any.whl", "kikolib-0.4.0-py3-none-any.whl", "other-0.5.1-py3-none-any.whl",
                     "kikolib-0.5.0.tar.gz", "kikolib-0.5.0rc1-py3-none-any.whl", "xkikolib-0.5.0-py3-none-any.whl"):
            with self.assertRaises(SystemExit, msg=name):
                kiko_target.wheel_version(Path(name))

    def test_prove_bundle_imports_the_bundle_and_refuses_one_that_does_not_import(self):
        """The mechanics of the staging-venv guard without a venv: the current Python plays the staging venv and the
        probe skips the kikolib import (the real probe is exercised by the install tests)."""
        probe = "import sys\nsys.path.insert(0, sys.argv[1])\nimport kiko_runtime_lib.server\n"
        good = {"kiko-lite/kiko_runtime_lib/__init__.py": b"", "kiko-lite/kiko_runtime_lib/server.py": b"X = 1\n"}
        bad = {"kiko-lite/kiko_runtime_lib/__init__.py": b"",
               "kiko-lite/kiko_runtime_lib/server.py": b"import kikolib_logstore_missing_xyz\n"}
        with mock.patch.object(kiko_target, "venv_python", return_value=Path(sys.executable)), \
                mock.patch.object(kiko_target, "_BUNDLE_PROBE", probe):
            (self.tmp / "ok").mkdir()
            kiko_target.prove_bundle(self.tmp / "ok", good)                         # imports: no exception
            (self.tmp / "no").mkdir()
            with self.assertRaises(SystemExit) as cm:
                kiko_target.prove_bundle(self.tmp / "no", bad)
        self.assertIn("does not run on the kikolib", str(cm.exception))
        self.assertIn("nothing was changed", str(cm.exception))
        self.assertIn("kikolib_logstore_missing_xyz", str(cm.exception))

    def test_pip_is_isolated_and_binary_only(self):
        with mock.patch.object(kiko_target.subprocess, "run") as run, \
                mock.patch.dict(os.environ, {"PIP_INDEX_URL": "http://evil.invalid/"}):
            kiko_target.pip_install(Path("py"), "x")
        cmd, env = run.call_args.args[0], run.call_args.kwargs["env"]
        for flag in ("--isolated", "--no-cache-dir", "--only-binary"):
            self.assertIn(flag, cmd)
        self.assertEqual(cmd[cmd.index("--only-binary") + 1], ":all:")
        self.assertNotIn("PIP_INDEX_URL", env)

    def old_install(self, chain_text: str, config: str | None = None) -> Path:
        d = self.tmp / "kiko"
        d.mkdir()
        (d / "install-record.json").write_text("{}", encoding="utf-8")
        (d / "kiko_chain.py").write_text(chain_text, encoding="utf-8")
        if config is not None:
            (d / "kiko-chain.json").write_text(config, encoding="utf-8")
        return d

    def test_previous_auth(self):
        self.assertIsNone(install.previous_auth(self.tmp / "none"))
        old_off = '    ("kiko-lite", kiko_cmd("serve", "--host", HOST, "--port", str(KIKO_PORT), "--no-auth"), env),\n'
        old_on = '    ("kiko-lite", kiko_cmd("serve", "--host", HOST, "--port", str(KIKO_PORT)), env),\n'
        self.assertFalse(install.previous_auth(self.old_install(old_off)))  # the hand-edited live chain
        shutil.rmtree(self.tmp / "kiko")
        self.assertTrue(install.previous_auth(self.old_install(old_on)))
        shutil.rmtree(self.tmp / "kiko")
        # kiko-chain.json wins over the chain text; the new chain's own text is never read as "off"
        new_chain = (WIN / "kiko_chain.py").read_text(encoding="utf-8")
        self.assertTrue(install.previous_auth(self.old_install(new_chain)))
        shutil.rmtree(self.tmp / "kiko")
        self.assertTrue(install.previous_auth(self.old_install(old_off, '{"auth": true}')))
        shutil.rmtree(self.tmp / "kiko")
        self.assertFalse(install.previous_auth(self.old_install(old_on, '{"auth": false}')))
        shutil.rmtree(self.tmp / "kiko")
        self.assertFalse(install.previous_auth(self.old_install(old_off, "not json")))  # falls back to the text


class ChainVenvAndAuth(unittest.TestCase):
    """kiko_chain.py: venv Python with a fallback to ../kikolib; kiko-chain.json decides --no-auth."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.app = Path(self._td.name) / "kiko"
        (self.app / "data").mkdir(parents=True)
        self._p = [mock.patch.object(kiko_chain, "HERE", self.app),
                   mock.patch.object(kiko_chain, "DATA", self.app / "data"),
                   mock.patch.dict(os.environ, {"KIKO_KIKOLIB_DIR": ""})]
        for p in self._p:
            p.start()

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()
        self._td.cleanup()

    def make_venv(self) -> Path:
        vpy = self.app / "venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        vpy.parent.mkdir(parents=True)
        vpy.write_bytes(b"")
        return vpy

    def test_fallback_without_venv(self):
        self.assertIsNone(kiko_chain.venv_python())
        self.assertEqual(kiko_chain.kiko_cmd("x")[0], sys.executable)
        path = kiko_chain.kiko_env()["PYTHONPATH"].split(os.pathsep)
        self.assertEqual(path, [str(self.app / "kiko-lite"), str(self.app.parent / "kikolib")])

    def test_venv_python_used(self):
        vpy = self.make_venv()
        self.assertEqual(kiko_chain.kiko_cmd("serve")[:4], [str(vpy), "-P", "-m", "kiko_lite"])
        self.assertEqual(kiko_chain.kiko_env()["PYTHONPATH"], str(self.app / "kiko-lite"))  # no ../kikolib

    def test_auth_from_config(self):
        cfg = self.app / "kiko-chain.json"
        self.assertTrue(kiko_chain.auth_on())  # missing: on
        for text, on in (('{"auth": false}', False), ('{"auth": true}', True), ("{}", True), ("[]", True),
                         ('{"auth": "no"}', True), ("garbage", True)):
            cfg.write_text(text, encoding="utf-8")
            self.assertEqual(kiko_chain.auth_on(), on, text)
            self.assertEqual("--no-auth" in kiko_chain.serve_args(), not on, text)
        self.assertEqual(kiko_chain.serve_args()[:5], ["serve", "--host", "127.0.0.1", "--port", "4000"])


class ChainPortEnv(unittest.TestCase):
    def test_ports_from_env(self):
        import importlib
        try:
            with mock.patch.dict(os.environ, {"KIKO_PORT": "4555", "KIKO_GW_PORT": "4556"}):
                importlib.reload(kiko_chain)
                self.assertEqual((kiko_chain.KIKO_PORT, kiko_chain.GW_PORT), (4555, 4556))
                self.assertIn("4556", kiko_chain.GW_BASE)
        finally:
            importlib.reload(kiko_chain)
        self.assertEqual((kiko_chain.KIKO_PORT, kiko_chain.GW_PORT), (4000, 4100))


class Confinement(unittest.TestCase):
    """Record entries are not trusted: nothing outside the app folder (or the Start Menu) is touched."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.app = self.tmp / "apps" / "x"
        self.app.mkdir(parents=True)
        self.outside = self.tmp / "apps" / "victim.txt"
        self.outside.write_text("precious")
        self.appdata = self.tmp / "appdata"
        self.appdata.mkdir()
        self._env = mock.patch.dict(os.environ, {"APPDATA": str(self.appdata)})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._td.cleanup()

    def record(self, created):
        (self.app / "install-record.json").write_text(json.dumps({"app": "x", "created": created}), encoding="utf-8")

    def run_uninstall(self):
        lines = []
        rc = uninstall.uninstall(self.app, False, lines.append)
        return rc, "\n".join(lines)

    def test_inside_rejects(self):
        for bad in ("", ".", "..", "../victim.txt", "a/../../victim.txt", "/etc/passwd", "C:/x", "C:x",
                    "\\\\host\\share\\f", "a/..", None):
            self.assertIsNone(uninstall._inside(self.app, bad), bad)
        self.assertEqual(uninstall._inside(self.app, "a/b.txt"), self.app / "a" / "b.txt")

    def test_traversal_absolute_and_empty_sha_skipped(self):
        keep = self.app / "keep.txt"
        keep.write_text("no sha")
        sha = portable.sha256_bytes(b"precious")
        self.record([
            {"path": "../victim.txt", "kind": "file", "sha256": sha},
            {"path": str(self.outside), "kind": "file", "sha256": sha},
            {"path": "keep.txt", "kind": "file", "sha256": ""},
            {"path": ".", "kind": "dir", "sha256": ""},
            {"path": "..", "kind": "dir", "sha256": ""},
            {"path": "../../x.lnk", "kind": "shortcut", "sha256": ""},
        ])
        (self.tmp / "apps" / "__pycache__").mkdir()  # an rglob on '..' would delete this
        (self.app / "__pycache__").mkdir()
        rc, out = self.run_uninstall()
        self.assertEqual(rc, 1, out)
        self.assertEqual(out.count("SKIPPED"), 6, out)
        self.assertEqual(self.outside.read_text(), "precious")
        self.assertTrue(keep.is_file())
        self.assertTrue((self.tmp / "apps" / "__pycache__").is_dir())
        self.assertTrue((self.app / "__pycache__").is_dir())
        self.assertTrue((self.app / "install-record.json").is_file())  # kept: not clean

    def test_shortcut_outside_start_menu_skipped(self):
        stray = self.appdata / "stray.txt"
        stray.write_text("x")
        self.record([{"path": "stray.txt", "kind": "shortcut", "sha256": ""}])
        rc, out = self.run_uninstall()
        self.assertEqual(rc, 1, out)
        self.assertTrue(stray.is_file())

    def test_verify_flags_bad_entries(self):
        self.record([{"path": "../victim.txt", "kind": "file", "sha256": "ab"},
                     {"path": "k.txt", "kind": "file", "sha256": ""}])
        (self.app / "k.txt").write_text("x")
        probs = portable.verify(self.app)
        self.assertTrue(any(p.startswith("unsafe path") for p in probs), probs)
        self.assertTrue(any(p.startswith("no sha256") for p in probs), probs)

    def test_rollback_confined(self):
        inst = portable.Installation("x", "1", self.app)
        inst.created.append({"path": "../victim.txt", "kind": "file", "sha256": ""})
        inst.rollback()
        self.assertEqual(self.outside.read_text(), "precious")

    def test_symlinked_entry_skipped(self):
        target = self.tmp / "elsewhere"
        target.mkdir()
        (target / "f.txt").write_text("precious")
        try:
            os.symlink(target, self.app / "link", target_is_directory=True)
        except (OSError, NotImplementedError, AttributeError):
            made = sys.platform == "win32" and subprocess.run(  # a junction needs no privilege
                ["cmd", "/c", "mklink", "/J", str(self.app / "link"), str(target)], capture_output=True).returncode == 0
            if not made:
                self.skipTest("cannot create symlinks here")
        sha = portable.sha256_bytes(b"precious")
        self.record([{"path": "link", "kind": "dir", "sha256": ""},
                     {"path": "link/f.txt", "kind": "file", "sha256": sha}])
        rc, out = self.run_uninstall()
        self.assertEqual(rc, 1, out)
        self.assertEqual((target / "f.txt").read_text(), "precious")
        self.assertTrue(target.is_dir())


class PurgeLink(unittest.TestCase):
    def test_purge_skips_linked_data(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            app, real = tmp / "app", tmp / "real"
            app.mkdir()
            real.mkdir()
            (real / "keep.txt").write_text("precious")
            try:
                os.symlink(real, app / "data", target_is_directory=True)
            except (OSError, NotImplementedError):
                if not (sys.platform == "win32" and subprocess.run(
                        ["cmd", "/c", "mklink", "/J", str(app / "data"), str(real)],
                        capture_output=True).returncode == 0):
                    self.skipTest("cannot create links here")
            (app / "install-record.json").write_text(json.dumps({"created": []}), encoding="utf-8")
            lines = []
            uninstall.uninstall(app, True, lines.append)
            self.assertEqual((real / "keep.txt").read_text(), "precious")
            self.assertTrue(any("SKIPPED data" in x for x in lines), lines)


class FinishFailure(unittest.TestCase):
    def test_failure_in_finish_rolls_back(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "apps" / "fake"

            def fake_target(d):
                inst = portable.Installation("fake", "1", d)
                inst.add_file("sub/a.txt", b"a")
                return inst

            with mock.patch.dict(install.TARGETS, {"fake": fake_target}), \
                    mock.patch.object(portable.Installation, "finish", side_effect=OSError("disk full")), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(OSError):
                    install.main(["fake", "--dest", str(dest)])
            self.assertFalse(dest.exists(), tree(dest))

    def test_failure_in_verify_rolls_back(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "apps" / "fake"

            def fake_target(d):
                inst = portable.Installation("fake", "1", d)
                inst.add_file("sub/a.txt", b"a")
                return inst

            with mock.patch.dict(install.TARGETS, {"fake": fake_target}), \
                    mock.patch.object(portable, "verify", return_value=["missing: a.txt"]), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(install.main(["fake", "--dest", str(dest)]), 1)
            self.assertFalse(dest.exists(), tree(dest))


class ChainStop(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.pidfile = Path(self._td.name) / "chain.pid"
        self._p = mock.patch.object(kiko_chain, "PIDFILE", self.pidfile)
        self._p.start()

    def tearDown(self):
        self._p.stop()
        self._td.cleanup()

    def stop(self):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            return kiko_chain.stop(), err.getvalue()

    def test_other_kiko_chain_path_not_killed(self):
        self.pidfile.write_text("4242\n")
        with mock.patch.object(kiko_chain, "proc_cmdline",
                               return_value=("python.exe", "python -I D:\\elsewhere\\kiko_chain.py")), \
                mock.patch.object(kiko_chain, "kill_tree") as kill:
            self.assertEqual(self.stop()[0], 1)
        kill.assert_not_called()

    def test_start_time_mismatch_not_killed(self):
        self.pidfile.write_text("4242\n111\n")
        with mock.patch.object(kiko_chain, "proc_cmdline",
                               return_value=("python.exe", str(kiko_chain.HERE / "kiko_chain.py"))), \
                mock.patch.object(kiko_chain, "proc_start", return_value="222"), \
                mock.patch.object(kiko_chain, "kill_tree") as kill:
            self.assertEqual(self.stop()[0], 1)
        kill.assert_not_called()

    def test_foreign_process_not_killed(self):
        self.pidfile.write_text("4242\n")
        with mock.patch.object(kiko_chain, "proc_cmdline", return_value=("python.exe", "python other.py")), \
                mock.patch.object(kiko_chain, "kill_tree") as kill:
            rc, err = self.stop()
        self.assertEqual(rc, 1)
        self.assertIn("NOT stopping", err)
        kill.assert_not_called()
        self.assertTrue(self.pidfile.is_file())

    def test_not_python_not_killed(self):
        self.pidfile.write_text("4242\n")
        with mock.patch.object(kiko_chain, "proc_cmdline", return_value=("notepad.exe", "x kiko_chain.py")), \
                mock.patch.object(kiko_chain, "kill_tree") as kill:
            self.assertEqual(self.stop()[0], 1)
        kill.assert_not_called()

    def test_our_chain_is_killed(self):
        self.pidfile.write_text("4242\n")
        with mock.patch.object(kiko_chain, "proc_cmdline",
                               return_value=("python.exe", f'"python.exe" -I "{kiko_chain.HERE / "kiko_chain.py"}"')), \
                mock.patch.object(kiko_chain, "kill_tree") as kill:
            self.assertEqual(self.stop()[0], 0)
        kill.assert_called_once_with(4242)
        self.assertFalse(self.pidfile.exists())

    def test_unverifiable_without_start_time_refused(self):
        self.pidfile.write_text("4242\n")  # old format: no creation time
        with mock.patch.object(kiko_chain, "proc_cmdline", return_value=None), \
                mock.patch.object(kiko_chain, "proc_image", return_value="python.exe"), \
                mock.patch.object(kiko_chain, "kill_tree") as kill:
            self.assertEqual(self.stop()[0], 1)
        kill.assert_not_called()

    def test_fallback_with_matching_start_time(self):
        self.pidfile.write_text("4242\n999\n")
        with mock.patch.object(kiko_chain, "proc_cmdline", return_value=None), \
                mock.patch.object(kiko_chain, "proc_image", return_value="python.exe"), \
                mock.patch.object(kiko_chain, "proc_start", return_value="999"), \
                mock.patch.object(kiko_chain, "kill_tree") as kill:
            self.assertEqual(self.stop()[0], 0)
        kill.assert_called_once_with(4242)

    def test_stale_pid_removed(self):
        self.pidfile.write_text("4242\n")
        with mock.patch.object(kiko_chain, "proc_cmdline", return_value=None), \
                mock.patch.object(kiko_chain, "proc_image", return_value=None), \
                mock.patch.object(kiko_chain, "kill_tree") as kill:
            self.assertEqual(self.stop()[0], 0)
        kill.assert_not_called()
        self.assertFalse(self.pidfile.exists())

    def test_real_foreign_python_survives(self):
        child = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(60)"])
        try:
            self.pidfile.write_text(f"{child.pid}\n")
            rc, err = self.stop()
            self.assertEqual(rc, 1, err)
            self.assertIsNone(child.poll())  # still running
        finally:
            child.kill()
            child.wait()


class NoWindow(unittest.TestCase):
    """Background children must not open a console window at logon (Windows: CREATE_NO_WINDOW)."""

    def test_flags_by_platform(self):
        with mock.patch.object(kiko_chain.sys, "platform", "win32"), \
                mock.patch.object(kiko_chain.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True):
            self.assertEqual(kiko_chain.no_window(), 0x08000000)
        with mock.patch.object(kiko_chain.sys, "platform", "linux"):
            self.assertEqual(kiko_chain.no_window(), 0)

    def test_run_spawns_with_no_window(self):
        calls = []

        class P:
            pid = 1
            def __init__(self, cmd, **kw):
                calls.append(kw)
            def poll(self):
                return None if len(calls) < 2 else 1  # runs until both are started, then stops
            def wait(self, timeout=None):
                return 1

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            with contextlib.ExitStack() as st:
                for name, val in (("DATA", td), ("LOGS", td / "l"), ("PIDFILE", td / "p")):
                    st.enter_context(mock.patch.object(kiko_chain, name, val))
                st.enter_context(mock.patch.object(kiko_chain, "port_open", side_effect=[False, False] + [True] * 9))
                st.enter_context(mock.patch.object(kiko_chain, "init_data"))
                st.enter_context(mock.patch.object(kiko_chain, "kill_tree"))
                st.enter_context(mock.patch.object(kiko_chain, "no_window", return_value=0x08000000))
                st.enter_context(mock.patch.object(kiko_chain.subprocess, "Popen", P))
                st.enter_context(mock.patch("signal.signal"))
                (td / "kiko.db").write_text("x")
                kiko_chain.run()
        self.assertEqual(len(calls), 2)  # gateway and kiko-lite
        self.assertTrue(all(c.get("creationflags") == 0x08000000 for c in calls), calls)

    def test_console_python_maps_pythonw(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "python.exe").write_text("x")
            pyw = str(Path(td) / "pythonw.exe")
            with mock.patch.object(kiko_chain.sys, "executable", pyw):
                self.assertEqual(kiko_chain.console_python(), str(Path(td) / "python.exe"))
            with mock.patch.object(kiko_chain.sys, "executable", str(Path(td) / "python.exe")):
                self.assertEqual(kiko_chain.console_python(), str(Path(td) / "python.exe"))
        with mock.patch.object(kiko_chain.sys, "executable", pyw):  # no python.exe next to it: keep pythonw
            self.assertEqual(kiko_chain.console_python(), pyw)

    def test_gateway_command_uses_python_exe_under_pythonw(self):
        cmds = []

        class P:
            pid = 1
            def __init__(self, cmd, **kw):
                cmds.append(cmd)
            def poll(self):
                return None if len(cmds) < 2 else 1
            def wait(self, timeout=None):
                return 1

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "python.exe").write_text("x")
            with contextlib.ExitStack() as st:
                for name, val in (("DATA", td), ("LOGS", td / "l"), ("PIDFILE", td / "p")):
                    st.enter_context(mock.patch.object(kiko_chain, name, val))
                st.enter_context(mock.patch.object(kiko_chain.sys, "executable", str(td / "pythonw.exe")))
                st.enter_context(mock.patch.object(kiko_chain, "venv_python", return_value=None))
                st.enter_context(mock.patch.object(kiko_chain, "port_open", side_effect=[False, False] + [True] * 9))
                st.enter_context(mock.patch.object(kiko_chain, "init_data"))
                st.enter_context(mock.patch.object(kiko_chain, "kill_tree"))
                st.enter_context(mock.patch.object(kiko_chain.subprocess, "Popen", P))
                st.enter_context(mock.patch("signal.signal"))
                (td / "kiko.db").write_text("x")
                kiko_chain.run()
        self.assertEqual(len(cmds), 2)
        for c in cmds:
            self.assertEqual(Path(c[0]).name, "python.exe", c)

    def test_detach_then_starts_tray_even_when_detach_fails(self):
        for rc in (0, 1):
            with mock.patch.object(kiko_chain, "detach", return_value=rc), \
                    mock.patch.object(kiko_chain, "start_then") as st:
                self.assertEqual(kiko_chain.main(["--detach", "--then", "x.exe"]), rc)
            st.assert_called_once_with("x.exe")

    def test_then_needs_detach(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            kiko_chain.main(["--then", "x.exe"])


@unittest.skipUnless(sys.platform == "win32", "COM shortcuts are Windows only")
class InstallTray(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp = Path(self._td.name).resolve()  # the installer resolves --dest (no 8.3 short names)
        self.apps = self.tmp / "apps"
        self.dest = self.apps / "kiko-tray"
        self.appdata = self.tmp / "appdata"
        self.env = dict(os.environ, APPDATA=str(self.appdata))
        (self.apps / "kiko").mkdir(parents=True)
        (self.apps / "kiko" / "install-record.json").write_text("{}", encoding="utf-8")
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as z:
            z.writestr("win-kiko-tray/kiko-tray.exe", b"MZ fake exe")
            z.writestr("win-kiko-tray/LICENSE", b"MIT")
            z.writestr("win-kiko-tray/kiko-tray.ini", b"command = evil")  # must be replaced by ours
        self.inner = inner.getvalue()
        self.zip_inner = self.tmp / "win-kiko-tray.zip"
        self.zip_inner.write_bytes(self.inner)
        self.zip_artifact = self.tmp / "artifact.zip"  # what "download artifact" gives: the zip in a zip
        with zipfile.ZipFile(self.zip_artifact, "w") as z:
            z.writestr("win-kiko-tray.zip", self.inner)

    def tearDown(self):
        self._td.cleanup()

    def test_flat_artifact_zip(self):
        flat = self.tmp / "flat.zip"  # CI artifact now: the files at the zip root
        with zipfile.ZipFile(flat, "w") as z:
            z.writestr("kiko-tray.exe", b"MZ flat exe")
            z.writestr("README.txt", b"hi")
            z.writestr("LICENSE", b"MIT")
        self.install(flat)
        self.assertEqual((self.dest / "kiko-tray.exe").read_bytes(), b"MZ flat exe")
        self.assertTrue((self.dest / "kiko-tray.ini").exists())

    def run_py(self, script, *args):
        return subprocess.run([sys.executable, "-I", str(script), *args], capture_output=True,
                              text=True, env=self.env)

    def install(self, zipf, *extra):
        r = self.run_py(WIN / "install.py", "tray", "--dest", str(self.dest), "--zip", str(zipf), *extra)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def lnk(self, name="kiko tray.lnk", sub="Microsoft/Windows/Start Menu/Programs/apps"):
        return self.appdata / sub / name

    def test_install_ini_shortcut_uninstall(self):
        self.install(self.zip_inner)
        self.assertEqual((self.dest / "kiko-tray.exe").read_bytes(), b"MZ fake exe")
        ini = (self.dest / "kiko-tray.ini").read_text(encoding="utf-8")
        kiko = self.apps / "kiko"
        self.assertIn(f'command = "{sys.executable}" "{kiko / "kiko_chain.py"}"', ini)
        self.assertNotIn("--detach", ini)
        self.assertNotIn("evil", ini)
        self.assertIn("port = 4000", ini)
        self.assertIn(f"token_file = {kiko / 'data' / 'api-token'}", ini)
        self.assertTrue(self.lnk().is_file())
        self.assertFalse(self.lnk("kiko tray.lnk", "Microsoft/Windows/Start Menu/Programs/Startup").exists())
        self.assertEqual(portable.verify(self.dest), [])
        rec = json.loads((self.dest / "install-record.json").read_text(encoding="utf-8"))
        self.assertEqual(rec["app"], "kiko-tray")
        self.assertIn("shortcut", [e["kind"] for e in rec["created"]])
        r = self.run_py(self.dest / "uninstall.py")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.lnk().exists())
        self.assertTrue((self.apps / "kiko").is_dir())  # the chain is untouched

    def test_artifact_zip_and_autostart(self):
        self.install(self.zip_artifact, "--autostart")
        self.assertTrue((self.dest / "kiko-tray.exe").is_file())
        startup = self.lnk("kiko autostart.lnk", "Microsoft/Windows/Start Menu/Programs/Startup")
        self.assertTrue(startup.is_file())
        info = winlnk.read_shortcut(startup)
        self.assertTrue(info["target"].lower().endswith(("pythonw.exe", "python.exe")), info)
        self.assertIn("--detach --then", info["args"])
        self.assertIn("kiko-tray.exe", info["args"])
        self.assertTrue(self.lnk().is_file())
        r = self.run_py(self.dest / "uninstall.py")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(startup.exists())
        self.assertFalse(self.lnk().exists())

    def test_autostart_removes_older_startup_entries(self):
        startup = self.appdata / "Microsoft/Windows/Start Menu/Programs/Startup"
        startup.mkdir(parents=True)
        (startup / "kiko autostart.cmd").write_text("@echo off")
        (startup / "kiko tray.lnk").write_text("x")
        self.install(self.zip_inner, "--autostart")
        self.assertFalse((startup / "kiko autostart.cmd").exists())
        self.assertFalse((startup / "kiko tray.lnk").exists())
        self.assertTrue((startup / "kiko autostart.lnk").is_file())

    def test_locked_shortcut_kept_not_crash(self):
        self.install(self.zip_inner)
        lnk = self.lnk()
        real = Path.unlink

        def locked(p, *a, **k):
            if p.name == "kiko tray.lnk":
                raise PermissionError(32, "in use")
            return real(p, *a, **k)

        out = []
        with mock.patch.dict(os.environ, {"APPDATA": str(self.appdata)}),                 mock.patch.object(Path, "unlink", locked), mock.patch.object(uninstall.time, "sleep") as sl:
            rc = uninstall.uninstall(self.dest, out=out.append)
        self.assertEqual(rc, 1)
        self.assertEqual(sl.call_count, 9)  # 10 tries, 9 pauses
        self.assertTrue(any("KEPT (locked)" in line for line in out), out)
        self.assertTrue(lnk.exists())
        self.assertTrue((self.dest / "install-record.json").exists())  # uninstall can be repeated
        with mock.patch.object(Path, "unlink", locked), mock.patch.object(winlnk.time, "sleep"),                 self.assertLogs("winlnk", "WARNING"):
            self.assertFalse(winlnk.delete_shortcut(lnk))
        with mock.patch.dict(os.environ, {"APPDATA": str(self.appdata)}):
            self.assertEqual(uninstall.uninstall(self.dest, out=out.append), 0)  # lock gone: clean
        self.assertFalse(lnk.exists())

    def test_lock_released_after_a_few_tries(self):
        f = self.tmp / "x.lnk"
        f.write_text("x")
        real, n = Path.unlink, [0]

        def flaky(p, *a, **k):
            n[0] += 1
            if n[0] < 4:
                raise PermissionError(32, "in use")
            return real(p, *a, **k)

        with mock.patch.object(Path, "unlink", flaky), mock.patch.object(winlnk.time, "sleep"):
            self.assertTrue(winlnk.delete_shortcut(f))
        self.assertFalse(f.exists())

    def test_non_dict_record_entry_aborts_reinstall(self):
        self.install(self.zip_inner)
        recp = self.dest / "install-record.json"
        rec = json.loads(recp.read_text(encoding="utf-8"))
        rec["created"].append("not a dict")
        recp.write_text(json.dumps(rec), encoding="utf-8")
        r = self.run_py(WIN / "install.py", "tray", "--dest", str(self.dest), "--zip", str(self.zip_inner))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertTrue((self.dest / "kiko-tray.exe").exists())

    def test_requires_kiko_and_zip(self):
        (self.apps / "kiko" / "install-record.json").unlink()
        r = self.run_py(WIN / "install.py", "tray", "--dest", str(self.dest), "--zip", str(self.zip_inner))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(self.dest.exists())
        r = self.run_py(WIN / "install.py", "tray", "--dest", str(self.dest))
        self.assertNotEqual(r.returncode, 0)

    def test_bad_zip_refused_clean(self):
        bad = self.tmp / "bad.zip"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("../evil.txt", b"x")
            z.writestr("kiko-tray.exe", b"x")
        r = self.run_py(WIN / "install.py", "tray", "--dest", str(self.dest), "--zip", str(bad))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(self.dest.exists())
        self.assertFalse((self.tmp / "evil.txt").exists())
        noexe = self.tmp / "noexe.zip"
        with zipfile.ZipFile(noexe, "w") as z:
            z.writestr("a.txt", b"x")
        r = self.run_py(WIN / "install.py", "tray", "--dest", str(self.dest), "--zip", str(noexe))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(self.dest.exists())


@unittest.skipUnless(sys.platform == "win32", "COM shortcuts are Windows only")
class Lnk(unittest.TestCase):
    def test_url_fallback(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            lnk = Path(td) / "Demo.lnk"
            with mock.patch.object(winlnk, "_com_write", side_effect=OSError("no COM")), \
                    self.assertLogs("winlnk", "WARNING"):
                res = winlnk.create_shortcut(lnk, Path(sys.executable))
            self.assertEqual(res["kind"], "url", res)
            self.assertTrue(res["path"].endswith(".url"))
            self.assertTrue(Path(res["path"]).is_file())
            self.assertFalse(lnk.exists())
            self.assertEqual(winlnk.read_shortcut(res["path"])["kind"], "url")

    def test_roundtrip(self):
        # ignore_cleanup_errors: Windows may hold the fresh .lnk briefly (scanner/shell) after COM release
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            lnk = Path(td) / "sub" / "Demo.lnk"
            target = Path(sys.executable)
            res = winlnk.create_shortcut(lnk, target, args="-I -c pass", workdir=td, description="demo")
            self.assertEqual(res["kind"], "lnk", res)
            back = winlnk.read_shortcut(res["path"])
            self.assertEqual(os.path.normcase(back["target"]), os.path.normcase(str(target)))
            self.assertEqual(back["args"], "-I -c pass")
            self.assertEqual(back["description"], "demo")
            self.assertTrue(winlnk.delete_shortcut(res["path"]))
            self.assertFalse(lnk.exists())


if __name__ == "__main__":
    unittest.main()
