# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Secret lookup: environment first, then the OS store (Credential Manager, Keychain, secret-tool, KWallet, DCOP)."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import factory, keystore

env = {"DEMO_API_KEY": "sk-from-env"}                       # normally os.environ (the default)
print("DEMO_API_KEY ->", keystore.get_secret("DEMO_API_KEY", env=env))
print("stores on this machine:", [name for name, _ in factory.available("keystore")] or "none")
# keystore.set_secret("DEMO_API_KEY", "sk-...") writes to the first store; KIKO_KEYSTORE_IMPL=<name> pins one
