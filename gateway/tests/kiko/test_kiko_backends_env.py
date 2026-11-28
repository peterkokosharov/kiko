# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Env scrub for backend children (docs/design/2026-11-28-backends-and-routing.md sec. 3.2), both spawn paths:
the supervisor child (``kiko_runtime_lib.backend``) and ``tools/win/kiko_chain.py`` -> kiko-lite / the gateway.
A fake backend script dumps its env; none of the scrubbed names may appear."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kiko_runtime_lib import backend as kbackend
from tests.kiko.test_kiko_runtime_lib_server import FAKE_GATEWAY, data, free_port  # noqa: F401

REPO = Path(__file__).resolve().parents[3]
LEAKY = {"ANTHROPIC_API_KEY": "a", "ANTHROPIC_AUTH_TOKEN": "b", "ANTHROPIC_BASE_URL": "http://127.0.0.1:4000",
         "CLAUDE_CODE_OAUTH_TOKEN": "c", "CLAUDE_CODE_USE_BEDROCK": "1", "CLAUDE_CODE_USE_VERTEX": "1",
         "CLAUDE_CODE_USE_FOUNDRY": "1", "OPENAI_API_KEY": "d", "OPENAI_BASE_URL": "http://x", "OPENAI_ORG_ID": "e",
         "CODEX_API_KEY": "f", "GEMINI_API_KEY": "g", "GOOGLE_API_KEY": "h", "GH_TOKEN": "i", "GITHUB_TOKEN": "j",
         "COPILOT_GITHUB_TOKEN": "k", "MASTER_KEY": "l", "CGW_TOKEN": "m", "KIKO_API_TOKEN": "n",
         "NVIDIA_API_KEY": "o", "CLAUDE_CONFIG_DIR": "/somewhere/else"}
KEPT = {"CLAUDE_CODE_MAX_OUTPUT_TOKENS": "4096", "SOME_PLAIN": "p"}

DUMP = r'''
import json, os, sys
open(sys.argv[1], "w", encoding="utf-8").write(json.dumps(dict(os.environ)))
'''


def _chain():
    spec = importlib.util.spec_from_file_location("kiko_chain_under_test", REPO / "tools" / "win" / "kiko_chain.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def leaky_env(monkeypatch):
    for k, v in {**LEAKY, **KEPT}.items():
        monkeypatch.setenv(k, v)


def test_child_env_drops_every_listed_name(leaky_env):
    env = {k.upper(): v for k, v in kbackend.child_env().items()}
    for name in LEAKY:
        assert name not in env, name
    for k, v in KEPT.items():
        assert env[k] == v
    assert "PATH" in env


def test_child_env_sets_config_dir_only_from_kiko(leaky_env, tmp_path):
    env = kbackend.child_env(config_dir=tmp_path / "sessions" / "x")
    assert env["CLAUDE_CONFIG_DIR"] == str(tmp_path / "sessions" / "x")


def test_supervisor_child_spawn_sees_no_scrubbed_name(data, tmp_path, leaky_env):  # noqa: F811
    dump = tmp_path / "env.json"
    script = tmp_path / "env_gateway.py"
    script.write_text(FAKE_GATEWAY.replace('print("fake gateway on"',
                                           f'import json, os\nopen({str(dump)!r}, "w").write(json.dumps(dict(os.environ)))\n'
                                           'print("fake gateway on"'), encoding="utf-8")
    cfg = tmp_path / "home" / "sessions" / "b1"
    bp = kbackend.BackendProcess(script, free_port(), data / "gwtoken", data / "logs", config_dir=cfg)
    bp.start()
    bp.stop()
    env = {k.upper(): v for k, v in json.loads(dump.read_text(encoding="utf-8")).items()}
    for name in LEAKY:
        if name != "CLAUDE_CONFIG_DIR":
            assert name not in env, name
    assert env["CLAUDE_CONFIG_DIR"] == str(cfg.resolve())
    assert env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "4096"


def test_chain_lists_equal_the_runtime_lists():
    chain = _chain()
    assert set(chain.GW_SCRUB) == set(kbackend.SCRUB_NAMES)
    assert set(chain.GW_SCRUB_PREFIXES) == set(kbackend.SCRUB_PREFIXES)


@pytest.mark.parametrize("which", ["kiko", "gateway"])
def test_kiko_chain_spawn_envs(leaky_env, tmp_path, which, monkeypatch):
    chain = _chain()
    monkeypatch.setattr(chain, "DATA", tmp_path / "data")  # kiko_env writes its tokens there, never in the repo
    env = chain.kiko_env() if which == "kiko" else chain.gateway_env()
    script = tmp_path / "dump.py"
    script.write_text(DUMP, encoding="utf-8")
    out = tmp_path / "env.json"
    subprocess.run([sys.executable, "-I", str(script), str(out)], env=env, check=True, stdin=subprocess.DEVNULL,
                   timeout=60)
    seen = {k.upper() for k in json.loads(out.read_text(encoding="utf-8"))}
    for name in ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN",
                 "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CONFIG_DIR"):
        assert name not in seen, (which, name)
    if which == "kiko":
        assert "NVIDIA_API_KEY" in seen  # provider keys read by env: references stay for kiko-lite
        assert "MASTER_KEY" in seen and "CGW_TOKEN" in seen  # kiko_chain sets them for kiko-lite itself
    else:
        for name in LEAKY:
            assert name not in seen, (which, name)
        assert "CLAUDE_CODE_MAX_OUTPUT_TOKENS" in seen
