# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Sonnet, Anthropic Opus
"""Fixtures for the kiko tests: an isolated home / database and an empty config folder for every test."""
import atexit
import os
import shutil
import tempfile
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Home isolation: runs at conftest import, before any kiko module is imported,
# so no test can resolve the real ~/.kiko/kiko.db (TASK #86).
# ---------------------------------------------------------------------------
_ISOLATED_HOME = Path(tempfile.mkdtemp(prefix="kiko_test_home_"))
atexit.register(shutil.rmtree, _ISOLATED_HOME, True)
_ISOLATED_DB = _ISOLATED_HOME / ".kiko" / "kiko.db"
_ISOLATED_DB.parent.mkdir(parents=True, exist_ok=True)
os.environ["HOME"] = str(_ISOLATED_HOME)
os.environ["USERPROFILE"] = str(_ISOLATED_HOME)
os.environ["KIKO_DB_PATH"] = str(_ISOLATED_DB)


@pytest.fixture(autouse=True)
def _isolate_config_dir(monkeypatch, tmp_path_factory):
    """Every test gets its own empty KIKO_CONFIG_DIR (kiko.toml, .env, logs): none reads or writes a real one (TASK #124).
    A test that needs a particular folder sets the variable itself."""
    monkeypatch.setenv("KIKO_CONFIG_DIR", str(tmp_path_factory.mktemp("kiko_cfg")))
