# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""TOML config: write keys with tomlwrite (comments survive), read them back with config / tomllib."""
import sys, pathlib, tempfile; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import config, tomlwrite

with tempfile.TemporaryDirectory() as tmp:
    env = {"KIKO_CONFIG_DIR": tmp}                                  # where kiko.toml lives (default ~/.kiko)
    path = config.toml_path(env)
    path.write_text("# my settings\n[kiko]\nbase_port = 4000  # proxy = base, web = base + 1\n", encoding="utf-8")
    tomlwrite.set_value(path, "kiko", "base_port", 5000)            # update in place, both comments stay
    tomlwrite.set_value(path, "app", "greeting", "hi")              # new section and key
    cfg = config.load_config(env)
    print(path.read_text(encoding="utf-8"), end="")
    print("base_port =", config.base_port(cfg), "| app.greeting =", config.get("app.greeting", config=cfg))
