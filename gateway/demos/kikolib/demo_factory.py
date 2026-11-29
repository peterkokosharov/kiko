# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Pluggable parts: two implementations of one kind; the factory picks the best one whose probe is OK."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import factory

factory.register("greeter", "fancy", probe=lambda: (False, "needs a GPU"), load=lambda: "*** hi ***", priority=5)
factory.register("greeter", "plain", probe=lambda: (True, "always there"), load=lambda: "hi", priority=10)
print("chosen:", factory.choose("greeter"))                 # lower priority wins, but fancy's probe failed
for row in factory.report():
    if row.get("kind") == "greeter":
        print(row)
