# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""The kikolib-pypi workflow's checks pass here, run with the exact commands from the YAML.

The tag check once ran `cd gateway && python -I -c 'import kikolib'`: -I drops the current folder from
sys.path, so kikolib was never found and every release tag failed. This test takes each step's `run:` block
verbatim from .github/workflows/kikolib-pypi.yml and runs it with bash from the repository root, as CI does.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "kikolib-pypi.yml"
BASH = shutil.which("bash")


def run_block(step_name: str) -> str:
    """The `run:` text of the step called `step_name` (block scalar `run: |` or a one-line `run:`)."""
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.strip() == f"- name: {step_name}")
    for i in range(start + 1, len(lines)):
        stripped = lines[i].strip()
        if stripped.startswith("- "):
            break
        if stripped.startswith("run:"):
            rest = stripped[len("run:"):].strip()
            if rest != "|":
                return rest
            indent = len(lines[i + 1]) - len(lines[i + 1].lstrip())
            body = []
            for ln in lines[i + 1:]:
                if ln.strip() and len(ln) - len(ln.lstrip()) < indent:
                    break
                body.append(ln[indent:])
            return "\n".join(body).rstrip() + "\n"
    raise AssertionError(f"no run: in step {step_name!r}")


def bash(script: str, tag: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, GITHUB_REF_NAME=tag)
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")  # `python` = this one
    env.pop("PYTHONPATH", None)
    return subprocess.run([BASH, "-c", script], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)


def current_version() -> str:
    sys.path.insert(0, str(ROOT / "gateway"))
    try:
        import kikolib
        return kikolib.__version__
    finally:
        sys.path.pop(0)


@pytest.mark.skipif(BASH is None, reason="needs bash (Git Bash on Windows)")
def test_tag_check_accepts_the_matching_tag():
    out = bash(run_block("Tag must equal kikolib.__version__"), f"kikolib-v{current_version()}")
    assert out.returncode == 0, out.stdout + out.stderr
    assert f"package={current_version()}" in out.stdout


@pytest.mark.skipif(BASH is None, reason="needs bash (Git Bash on Windows)")
def test_tag_check_refuses_another_tag():
    out = bash(run_block("Tag must equal kikolib.__version__"), "kikolib-v0.0.0")
    assert out.returncode != 0
    assert f"package={current_version()}" in out.stdout  # the import worked; only the comparison failed


@pytest.mark.skipif(BASH is None, reason="needs bash (Git Bash on Windows)")
def test_manifest_step_passes():
    out = bash(run_block("SHA256SUMS matches the package"), "kikolib-v0")
    assert out.returncode == 0, out.stdout + out.stderr


def test_build_tools_are_pinned():
    build = run_block("Build sdist + wheel (hatchling, build-time only)")
    for tool in ("build==", "twine==", "hatchling=="):
        assert tool in build
    assert "--no-isolation" in build  # so the pinned hatchling is the one that builds
