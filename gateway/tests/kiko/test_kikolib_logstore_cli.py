# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kikolib.logstore.cli: show / check / where, line-preserving edits, usage, enforce, export, import, exit codes."""
import logging
import re
import subprocess
import sys
import time

import pytest

from kikolib import logstore
from kikolib.logstore import cli

if __package__:
    from .logstore_support import GATEWAY, clean_logging, fill_db, rows, write_ini  # noqa: F401
else:
    from logstore_support import GATEWAY, clean_logging, fill_db, rows, write_ini  # noqa: F401

INI = """# the logs of tapp
[defaults]
retention_days = 7
max_mb = 64

# bodies
[backend.bodies]
type = sqlite
path = logs/logs.db
body = full

[backend.app]
type = file
path = logs/app.log
retention_days = 14

[backend.mem]
type = memory

[logger.tapp.bodies]
level = INFO
to = bodies
propagate = no

# the whole program
[logger.tapp]
level = DEBUG
to = app, mem

[logger.root]
level = WARNING
to = mem
"""


@pytest.fixture
def ini(tmp_path):
    return write_ini(tmp_path / "logs.ini", INI)


def run(capsys, ini, *args):
    code = cli.main(["--app", "tapp", "--ini", str(ini), *args])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_show_lists_routes_backends_and_limits(ini, capsys):
    code, out, _ = run(capsys, ini, "show")
    assert code == 0 and "tapp.bodies" in out and "-> bodies  (no propagate)" in out.replace("  ", "  ")
    assert re.search(r"bodies\s+sqlite\s+7 days, 64 MB", out) and re.search(r"app\s+file\s+14 days, 64 MB", out)


def test_check_prints_the_bound_and_exits_2_on_a_bad_file(ini, capsys, tmp_path):
    code, out, _ = run(capsys, ini, "check")
    assert code == 0 and "most disk the bounded logs can take: 128 MB" in out
    bad = write_ini(tmp_path / "bad.ini", "[backend.x]\ntype = file\npath = a.log\nretention_days = 0\n")
    code, _, err = run(capsys, bad, "check")
    assert code == 2 and "retention_days" in err


def test_a_kept_backend_is_shown_as_kept(tmp_path, capsys):
    ini = write_ini(tmp_path / "logs.ini", "[backend.a]\ntype = file\npath = a.jsonl\nkeep = yes\n")
    code, out, _ = run(capsys, ini, "check")
    assert code == 0 and "KEPT (business)" in out and "can take: 0 MB" in out


def test_where_agrees_with_the_real_routing(ini, capsys):
    store = logstore.configure("tapp", ini, env={}, exe_dir=None)
    for logger, level in (("tapp", "DEBUG"), ("tapp.bodies.x", "INFO"), ("tapp.web", "INFO"), ("other", "ERROR"),
                          ("other", "INFO")):
        _, out, _ = run(capsys, ini, "where", logger, "--level", level)
        shown = {line.split()[0] for line in out.splitlines() if "(" in line}
        assert shown == {n for n, _ in store.where(logger, level)}, (logger, level)
        before = len(store.handlers["mem"][1].entries)
        logging.getLogger(logger).log(logging.getLevelNamesMapping()[level], "probe")
        assert (len(store.handlers["mem"][1].entries) > before) == ("mem" in shown), (logger, level)
    assert "reaches no backend" in run(capsys, ini, "where", "other", "--level", "INFO")[1]


def test_route_set_add_and_remove_keep_comments_and_write_a_backup(ini, capsys):
    assert run(capsys, ini, "route", "tapp.web", "app", "--level", "info")[0] == 0
    assert run(capsys, ini, "set", "app", "retention_days=3", "max_mb=9")[0] == 0
    assert run(capsys, ini, "add-backend", "err", "type=stderr", "level=ERROR")[0] == 0
    assert run(capsys, ini, "set", "logger.root", "to=err")[0] == 0
    text = ini.read_text(encoding="utf-8")
    for comment in ("# the logs of tapp", "# bodies", "# the whole program"):
        assert comment in text
    assert "[logger.tapp.web]\nto = app\nlevel = INFO" in text and "retention_days = 3" in text
    assert text.index("[backend.err]") > text.index("[logger.root]")             # appended at the end, nothing moved
    assert run(capsys, ini, "set", "app", "max_mb=")[0] == 0                       # an empty value removes the key
    assert "max_mb = 9" not in ini.read_text(encoding="utf-8")
    assert (ini.parent / "logs.ini.bak").exists()
    assert run(capsys, ini, "remove", "logger.tapp.web")[0] == 0
    assert "tapp.web" not in ini.read_text(encoding="utf-8")


def test_a_bad_edit_exits_2_and_leaves_the_file_alone(ini, capsys):
    before = ini.read_bytes()
    for args in (("set", "app", "max_mb=0"), ("route", "tapp", "nosuch"), ("add-backend", "x", "path=a.log"),
                 ("add-backend", "app", "type=null"), ("remove", "nosuch"), ("set", "app", "oops")):
        code, _, err = run(capsys, ini, *args)
        assert code == 2 and err.startswith("error:"), args
    assert run(capsys, ini, "remove", "app")[0] == 2                              # logger.tapp still routes to it
    assert ini.read_bytes() == before and not (ini.parent / "logs.ini.bak").exists()


def seed_old_and_new(db):
    now = time.time()
    fill_db(db, [{"logger": "tapp.bodies", "msg": f"old{i}", "ts": now - 30 * 86400 + i, "rid": f"o{i}"}
                 for i in range(20)] + [{"logger": "tapp.bodies", "msg": "fresh", "ts": now - 60, "rid": "n"}])


def test_usage_and_enforce_apply_retention(ini, capsys, tmp_path):
    db = tmp_path / "logs" / "logs.db"
    code, out, _ = run(capsys, ini, "usage")
    assert code == 0 and "no data yet" in out
    seed_old_and_new(db)
    out = run(capsys, ini, "usage")[1]
    assert re.search(r"bodies: sqlite 21 records", out)
    code, out, _ = run(capsys, ini, "enforce", "bodies")
    assert code == 0 and "removed 20" in out
    assert rows(db, "SELECT rid FROM log") == [("n",)]
    assert run(capsys, ini, "enforce", "mem")[0] == 2


def test_export_then_import_through_the_cli_twice(ini, capsys, tmp_path):
    db = tmp_path / "logs" / "logs.db"
    fill_db(db, [{"logger": "tapp.bodies", "msg": f"m{i}", "ts": time.time() - 100 + i, "rid": f"r{i}", "body": "b"}
                 for i in range(5)] + [{"logger": "tapp.web", "msg": "w", "ts": time.time() - 50}])
    out_zip = tmp_path / "ex" / "o.zip"
    code, out, _ = run(capsys, ini, "export", str(out_zip), "--logger", "tapp.bodies", "--no-bodies")
    assert code == 0 and "exported 5 records" in out
    other = tmp_path / "analysis.db"
    assert "added 5" in run(capsys, ini, "import", str(out_zip), "--db", str(other))[1]
    assert "added 0" in run(capsys, ini, "import", str(out_zip), "--db", str(other))[1]
    code, out, err = run(capsys, ini, "import", str(out_zip), "--backend", "bodies")
    assert code == 0 and "added 0" in out
    assert rows(other, "SELECT COUNT(*) FROM body") == [(0,)]


def test_import_into_a_live_backend_warns_about_retention_and_a_bad_member_exits_1(ini, capsys, tmp_path):
    import zipfile
    db = tmp_path / "logs" / "logs.db"
    fill_db(db, [{"logger": "tapp.bodies", "msg": "x", "ts": 1_700_000_000.0, "rid": "r"}])
    z = tmp_path / "o.zip"
    other_db = tmp_path / "o.db"
    fill_db(other_db, [{"logger": "tapp.bodies", "msg": "old one", "ts": 1_600_000_000.0, "rid": "q"}])
    assert run(capsys, ini, "export", str(z), "--db", str(other_db))[0] == 0
    code, out, err = run(capsys, ini, "import", str(z), "--backend", "bodies")
    assert code == 0 and "added 1" in out and "deleted at the next enforce" in err
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(z) as zin, zipfile.ZipFile(bad, "w") as zout:
        for name in zin.namelist():
            data = zin.read(name)
            zout.writestr(name, data.replace(b"old one", b"OLD ONE") if name.startswith("records-") else data)
    code, _, err = run(capsys, ini, "import", str(bad), "--db", str(tmp_path / "x.db"))
    assert code == 1 and "refused member" in err


def test_export_without_a_database_name_or_file_exits_2(tmp_path, capsys):
    two = write_ini(tmp_path / "logs.ini", "[backend.a]\ntype = sqlite\npath = a.db\n[backend.b]\ntype = sqlite\npath = b.db\n")
    assert run(capsys, two, "export", str(tmp_path / "o.zip"))[0] == 2
    assert run(capsys, two, "export", str(tmp_path / "o.zip"), "--backend", "a")[0] == 2      # a.db does not exist


def test_emit_writes_through_the_configured_routing(ini, capsys, tmp_path):
    assert run(capsys, ini, "emit", "tapp.web", "info", "hello from the cli")[0] == 0
    segments = list((tmp_path / "logs").glob("app-*.log"))
    assert len(segments) == 1 and "hello from the cli" in segments[0].read_text(encoding="utf-8")


def test_python_dash_m_runs_the_cli(ini, tmp_path):
    proc = subprocess.run([sys.executable, "-m", "kikolib.logstore.cli", "--app", "tapp", "--ini", str(ini), "routes"],
                          capture_output=True, text=True, cwd=GATEWAY, timeout=120)
    assert proc.returncode == 0 and "tapp.bodies" in proc.stdout
