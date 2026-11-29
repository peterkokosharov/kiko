# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Unit tests of tools/run_tests.py: the ctest summary parser (real outputs from the CI runs) and the
kiko-lite vs PyPI kikolib suite without network.

Run from the repo root: python -I -m unittest discover -s tools/tests
"""
import sys
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_tests  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "gateway" / "tools"))
import kiko_lite_bundle  # noqa: E402

LINUX = """Test project /home/runner/work/kiko/kiko/build
      Start  1: config
 1/7 Test  #1: config ............................   Passed    0.00 sec

100% tests passed, 0 tests failed out of 7

Total Test time (real) =   0.05 sec
"""

WINDOWS = """Test project D:/a/kiko/kiko/build
    Start 7: socket
7/7 Test #7: socket ............................   Passed    0.02 sec

100% tests passed out of 7

Total Test time (real) =   0.30 sec
"""

FAILING = """86% tests passed, 1 tests failed out of 7

The following tests FAILED:
	  3 - json (Failed)
"""

FAILING_NEW = "86% tests passed out of 7\n"


class ParseCtest(unittest.TestCase):
    def test_linux_form(self):
        self.assertEqual(run_tests.parse_ctest(LINUX), (7, 0))

    def test_windows_form(self):
        self.assertEqual(run_tests.parse_ctest(WINDOWS), (7, 0))

    def test_failures(self):
        self.assertEqual(run_tests.parse_ctest(FAILING), (6, 1))
        self.assertEqual(run_tests.parse_ctest(FAILING_NEW), (6, 1))

    def test_no_summary(self):
        self.assertIsNone(run_tests.parse_ctest("nothing here"))


def fake_bundle(out_dir, *a, **k):
    out_dir.mkdir(parents=True, exist_ok=True)
    z = out_dir / "kiko-lite-x.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("kikolib/__init__.py", "")
        f.writestr("kiko_lite/__init__.py", "")
    return z


class LitePypi(unittest.TestCase):
    def test_no_network_is_not_run(self):
        calls = []

        def fake_run(cmd, cwd=None, env=None, timeout=3000):
            calls.append(cmd)
            if "pip" in cmd:
                return 1, ("WARNING: Retrying (Retry(total=0, connect=None, read=None, redirect=None, status=None)) "
                           "after connection broken by 'NewConnectionError(...: Failed to establish a new connection: "
                           "[Errno 11001] getaddrinfo failed')': /simple/kikolib/\n"
                           "ERROR: Could not find a version that satisfies the requirement kikolib==0.3.1")
            return 0, ""
        with mock.patch.object(kiko_lite_bundle, "build", fake_bundle), mock.patch.object(run_tests, "run", fake_run):
            r = run_tests.suite_lite_pypi()
        self.assertEqual(r.status, run_tests.NOT_RUN)
        self.assertIn("no network?", r.note)
        self.assertIn("kikolib==0.3.1", calls[1])
        self.assertFalse(any("pytest" == c for cmd in calls for c in cmd[2:3]))  # pytest never started

    def test_pinned_spec_missing_on_pypi_fails(self):
        """PyPI answered but has no such version (yanked, typo in the pin): FAIL, not NOT RUN."""
        def fake_run(cmd, cwd=None, env=None, timeout=3000):
            if "pip" in cmd:
                return 1, ("ERROR: Could not find a version that satisfies the requirement kikolib==0.3.1 "
                           "(from versions: 0.3.2)\nERROR: No matching distribution found for kikolib==0.3.1")
            return 0, ""
        with mock.patch.object(kiko_lite_bundle, "build", fake_bundle), mock.patch.object(run_tests, "run", fake_run):
            r = run_tests.suite_lite_pypi()
        self.assertEqual(r.status, "FAIL")
        self.assertEqual(r.failed, 1)

    def test_wrong_kikolib_version_fails(self):
        def fake_run(cmd, cwd=None, env=None, timeout=3000):
            return (0, "0.3.2") if "-c" in cmd else (0, "")
        with mock.patch.object(kiko_lite_bundle, "build", fake_bundle), mock.patch.object(run_tests, "run", fake_run):
            r = run_tests.suite_lite_pypi()
        self.assertEqual(r.status, "FAIL")

    def test_dirty_bundle_is_not_run(self):
        def boom(*a, **k):
            raise kiko_lite_bundle.BundleError("bundled files differ from git HEAD (commit or revert them first):\n  x")
        with mock.patch.object(kiko_lite_bundle, "build", boom):
            r = run_tests.suite_lite_pypi()
        self.assertEqual(r.status, run_tests.NOT_RUN)
        self.assertIn("differ from git HEAD", r.note)


if __name__ == "__main__":
    unittest.main()
