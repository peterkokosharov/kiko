# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""claude-personal launchers (docs/design/2026-11-28-backends-and-routing.md sec. 3.3): a fake ``claude`` on PATH
dumps its env and argv through both wrappers (.cmd on Windows, sh where a POSIX shell exists). No window opens."""
import json
import os
import shutil
import subprocess
import sys

import pytest

from kiko_lite import launchers

DUMP = "import json, os, sys\nopen(os.environ['DUMP_TO'], 'w').write(json.dumps({'env': dict(os.environ), " \
       "'argv': sys.argv[1:]}))\n"
LEAKY = {"ANTHROPIC_API_KEY": "a", "ANTHROPIC_AUTH_TOKEN": "b", "ANTHROPIC_BASE_URL": "http://127.0.0.1:4000",
         "CLAUDE_CODE_OAUTH_TOKEN": "c", "CLAUDE_CODE_USE_BEDROCK": "1", "CLAUDE_CODE_USE_VERTEX": "1",
         "CLAUDE_CONFIG_DIR": "/somewhere/else"}


def _env(tmp_path, fake_dir):
    env = {k: v for k, v in os.environ.items() if k.upper() not in LEAKY}
    env.update(LEAKY)
    env["PATH"] = str(fake_dir) + os.pathsep + env.get("PATH", "")
    env["DUMP_TO"] = str(tmp_path / "dump.json")
    env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = "4096"
    return env


def _check(tmp_path, home):
    got = json.loads((tmp_path / "dump.json").read_text())
    env = {k.upper(): v for k, v in got["env"].items()}
    for name in LEAKY:
        if name != "CLAUDE_CONFIG_DIR":
            assert name not in env, name
    want = str(home.resolve() / "sessions" / "claude-personal")
    assert os.path.normcase(os.path.normpath(env["CLAUDE_CONFIG_DIR"])) == os.path.normcase(want)
    assert env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "4096"
    return got["argv"]


def test_write_launchers(tmp_path):
    home = tmp_path / "data"
    paths = launchers.write_launchers(home, tmp_path / "bin")
    assert [p.name for p in paths] == ["claude-personal.cmd", "claude-personal"]
    assert (home / "sessions" / "claude-personal").is_dir()
    assert launchers.default_dir(home) == tmp_path
    assert launchers.default_dir(tmp_path / "kh") == tmp_path / "kh" / "bin"
    with pytest.raises(ValueError):
        launchers.cmd_text(tmp_path / "a%b")


@pytest.mark.skipif(sys.platform != "win32", reason="cmd.exe")
def test_cmd_launcher_with_a_fake_claude(tmp_path):
    home = tmp_path / "data"
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "dump.py").write_text(DUMP)
    (fake / "claude.cmd").write_text(f'@"{sys.executable}" -I "{fake / "dump.py"}" %*\r\n')
    (launcher,) = [p for p in launchers.write_launchers(home, tmp_path / "bin") if p.suffix == ".cmd"]
    subprocess.run(["cmd", "/d", "/c", str(launcher), "auth", "login", "x y"], env=_env(tmp_path, fake),
                   check=True, timeout=60, stdin=subprocess.DEVNULL, capture_output=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    assert _check(tmp_path, home) == ["auth", "login", "x y"]


@pytest.mark.skipif(shutil.which("sh") is None, reason="no POSIX sh")
def test_sh_launcher_with_a_fake_claude(tmp_path):
    home = tmp_path / "data"
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "dump.py").write_text(DUMP)
    py = sys.executable.replace("\\", "/")
    (fake / "claude").write_text(f'#!/bin/sh\nexec "{py}" -I "{(fake / "dump.py").as_posix()}" "$@"\n', newline="\n")
    os.chmod(fake / "claude", 0o755)
    (launcher,) = [p for p in launchers.write_launchers(home, tmp_path / "bin") if p.suffix != ".cmd"]
    env = _env(tmp_path, fake)
    if sys.platform == "win32":  # Git Bash: PATH in POSIX form for the fake claude
        env["PATH"] = "/" + fake.as_posix().replace(":", "", 1) + ":" + "/usr/bin:/bin"
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    subprocess.run([shutil.which("sh"), str(launcher).replace("\\", "/"), "auth", "login", "x y"], env=env,
                   check=True, timeout=60, stdin=subprocess.DEVNULL, capture_output=True, **kw)
    assert _check(tmp_path, home) == ["auth", "login", "x y"]
