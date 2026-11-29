# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Reading a .env file: values stay in the object (os.environ is never touched); a changed file is re-read."""
import sys, pathlib, tempfile; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # kikolib/
from kikolib import dotenv

print(dotenv.parse('# comment\nAPI_KEY=abc123\nexport NAME="Kiko Lite"\n'))
with tempfile.TemporaryDirectory() as tmp:
    env_file = pathlib.Path(tmp, ".env")
    env_file.write_text("TOKEN=first\n", encoding="utf-8")
    watched = dotenv.WatchedFile(env_file, ttl=0)            # ttl=0: look at the file on every get()
    print(watched.get("TOKEN"), "version", watched.version())
