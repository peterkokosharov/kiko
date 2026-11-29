# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""YAML config: read a LiteLLM-style file safely, change it, write it back (comments are not kept)."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import yaml_utils

text = """model_list:            # one entry per model
  - model_name: fast
    litellm_params: {model: openai/small, api_key: os.environ/OPENAI_API_KEY, timeout: 30}
prompt: |
  Be brief.
  Answer in English.
"""
conf = yaml_utils.load(text)                                    # dicts, lists, str/int/float/bool/None only
conf["model_list"][0]["litellm_params"]["timeout"] = 60
print(yaml_utils.dump(conf, comments=["written by demo_yaml_config.py"]), end="")
try:
    yaml_utils.load("a: !!python/object:os.system x")           # tags, anchors, aliases: refused, never run
except yaml_utils.YAMLError as e:
    print("refused:", e)
