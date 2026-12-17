# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""Child process of the kikolib.logstore tests (run by them with the current Python; not a test module).

    logstore_worker.py sqlite DB COUNT TAG MAX_MB   write COUNT records, print "done <dropped>"
    logstore_worker.py hold DIR NAME                open a file backend, print "ready" or "fallback", wait for stdin EOF
    logstore_worker.py forever DIR NAME             write file records until killed, print "started" after the first
    logstore_worker.py forever-sqlite DB            same for a sqlite backend
"""
import logging
import random
import string
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from kikolib.logstore import FileBackend, Limits, MemoryBackend, RecordOptions, SqliteBackend  # noqa: E402


def record(i: int, tag: str = "w", size: int = 1500) -> logging.LogRecord:
    text = "".join(random.Random(i).choices(string.ascii_letters, k=size))
    return logging.getLogger("worker").makeRecord("worker", logging.INFO, __file__, 1, text, (), None,
                                                   extra={"rid": f"{tag}-{i}", "body": text})


def main(argv: list[str]) -> int:
    mode = argv[0]
    full = RecordOptions(body="full", fmt="jsonl")
    if mode == "sqlite":
        db, count, tag, mb = Path(argv[1]), int(argv[2]), argv[3], int(argv[4])
        backend = SqliteBackend("w", db, Limits(3650, mb), full)
        for i in range(count):
            backend.handle(record(i, tag))
        print("done", backend.dropped, flush=True)
        backend.close()
    elif mode == "hold":
        fallback = MemoryBackend(RecordOptions())
        backend = FileBackend(argv[2], Path(argv[1]) / (argv[2] + ".log"), Limits(), full, fallback=fallback)
        backend.handle(record(0, "hold"))
        print("ready" if backend.usage()["available"] else "fallback", flush=True)
        sys.stdin.read()
        backend.close()
    elif mode == "forever":
        backend = FileBackend("f", Path(argv[1]) / (argv[2] + ".log"), Limits(), full)
        i = 0
        while True:
            backend.handle(record(i, "k"))
            if i == 20:
                print("started", flush=True)
            i += 1
    elif mode == "forever-sqlite":
        backend = SqliteBackend("s", Path(argv[1]), Limits(), full)
        i = 0
        while True:
            backend.handle(record(i, "k"))
            if i == 20:
                print("started", flush=True)
            i += 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
