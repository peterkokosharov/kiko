# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kikolib.logstore lookup helpers (read-only questions for a web page or a spy) and the restore of logger state."""
import logging

from kikolib import logstore

if __package__:
    from .logstore_support import clean_logging, make_record, write_ini  # noqa: F401
else:
    from logstore_support import clean_logging, make_record, write_ini  # noqa: F401

INI = """[backend.db]
type = sqlite
path = data/x.db
[backend.txt]
type = file
path = data/x.log
[logger.app.bodies]
to = db
propagate = no
[logger.app]
to = txt
level = INFO
[logger.root]
to = txt
"""


def test_paths_come_from_the_routing_and_nothing_is_created(tmp_path):
    ini = write_ini(tmp_path / "logs.ini", INI)
    cfg, found = logstore.load_config("app", ini, {}, None)
    assert found == ini
    assert logstore.backend_path(cfg, "app.bodies", "sqlite") == tmp_path / "data" / "x.db"
    assert logstore.backend_path(cfg, "app.bodies", "file") is None                 # propagate = no: only the db
    assert logstore.backend_path(cfg, "app.web", "file") == tmp_path / "data" / "x.log"
    assert logstore.current_segment(cfg, "app.web") is None
    assert not (tmp_path / "data").exists()


def test_the_newest_segment_is_found_and_a_bad_file_gives_the_default(tmp_path):
    ini = write_ini(tmp_path / "logs.ini", INI)
    data = tmp_path / "data"
    data.mkdir()
    for name in ("x-20270101-001.log", "x-20270102-001.log", "x-20270102-002.log", "other-20270103-001.log"):
        (data / name).write_text("", encoding="utf-8")
    cfg, _ = logstore.load_config("app", ini, {}, None)
    assert logstore.current_segment(cfg, "app.web") == data / "x-20270102-002.log"
    write_ini(ini, "[backend.x]\ntype = file\npath = a.log\nretention_days = 0\n")
    cfg, found = logstore.load_config("app", ini, {}, None)
    assert found is None and logstore.backend_path(cfg, "any", "file") is None


def test_close_gives_every_logger_back_as_it_was(tmp_path):
    root = logging.getLogger()
    named = logging.getLogger("restore.me")
    named.setLevel(logging.ERROR)
    named.propagate = False
    before = (root.level, root.propagate, named.level, named.propagate)
    ini = write_ini(tmp_path / "logs.ini", "[backend.m]\ntype = memory\n[logger.root]\nlevel = DEBUG\nto = m\n"
                                           "[logger.restore.me]\nlevel = INFO\nto = m\npropagate = yes\n")
    logstore.configure("app", ini, env={}, exe_dir=None)
    assert root.level == logging.DEBUG and named.level == logging.INFO and named.propagate
    logstore.shutdown()
    assert (root.level, root.propagate, named.level, named.propagate) == before
