# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kikolib.logstore configuration: lookup order, routing by logger name, env overrides, bad files, reload."""
import logging
import textwrap

import pytest

from kikolib import logstore
from kikolib.logstore import config as cfgmod

if __package__:
    from .logstore_support import clean_logging, write_ini  # noqa: F401  (clean_logging is an autouse fixture)
else:
    from logstore_support import clean_logging, write_ini  # noqa: F401

APP = "tapp"
ENV_BASE = {"TAPP_CONFIG_DIR": ""}


def mem_ini(**routes):
    """An ini with memory backends m1, m2, err (stderr) and the given logger sections {name: 'to=...'}."""
    text = "[backend.m1]\ntype = memory\n[backend.m2]\ntype = memory\n"
    for name, body in routes.items():
        text += f"[logger.{name}]\n" + body.replace("; ", "\n") + "\n"
    return text


def user(store, name):
    """Messages of a memory backend without the store's own housekeeping lines."""
    return [m for m in store.handlers[name][1].messages() if not m.startswith("logs.ini")]


# ---- lookup order ------------------------------------------------------------------------------------------

def test_lookup_order_first_file_wins_without_merging(tmp_path):
    arg, named, exe, conf = (tmp_path / n / "logs.ini" for n in ("arg", "named", "exe", "conf"))
    for f in (arg, named, exe, conf):
        f.parent.mkdir()
        f.write_text("[logger.root]\nto = null\n", encoding="utf-8")
    env = {"TAPP_LOGS_INI": str(named), "TAPP_CONFIG_DIR": str(conf.parent)}
    assert cfgmod.find_ini(APP, arg, env, exe.parent)[0] == arg
    assert cfgmod.find_ini(APP, None, env, exe.parent)[0] == named
    assert cfgmod.find_ini(APP, None, {"TAPP_CONFIG_DIR": str(conf.parent)}, exe.parent)[0] == exe
    assert cfgmod.find_ini(APP, None, {"TAPP_CONFIG_DIR": str(conf.parent)}, None)[0] == conf
    assert cfgmod.find_ini(APP, None, {"TAPP_CONFIG_DIR": str(tmp_path / "none")}, None)[0] is None


def test_named_file_that_does_not_exist_warns_and_lookup_goes_on(tmp_path):
    conf = tmp_path / "conf"
    conf.mkdir()
    (conf / "logs.ini").write_text("", encoding="utf-8")
    env = {"TAPP_LOGS_INI": str(tmp_path / "gone.ini"), "TAPP_CONFIG_DIR": str(conf)}
    found, warnings = cfgmod.find_ini(APP, tmp_path / "nope.ini", env, None)
    assert found == conf / "logs.ini"
    assert len(warnings) == 2 and "nope.ini" in warnings[0] and "gone.ini" in warnings[1]


def test_no_file_uses_builtin_default_warning_to_stderr(tmp_path, capsys):
    store = logstore.configure(APP, env={"TAPP_CONFIG_DIR": str(tmp_path / "none")}, exe_dir=None)
    assert store.config.source == ""
    logging.getLogger("whatever.deep").info("quiet")
    logging.getLogger("whatever.deep").warning("loud")
    err = capsys.readouterr().err
    assert "loud" in err and "quiet" not in err


# ---- routing -----------------------------------------------------------------------------------------------

DESIGN_ROUTES = """
[backend.bodies]
type = memory
[backend.app]
type = memory
[backend.audit]
type = memory
[backend.err]
type = memory
level = WARNING
[logger.kiko.bodies]
level = INFO
to = bodies
propagate = no
[logger.kiko]
to = app, err
[logger.rex.audit]
to = audit
propagate = no
[logger.root]
level = WARNING
to = err
"""
NAMES = ["kiko", "kiko.bodies", "kiko.bodies.deep", "kiko.web", "kiko.web.ui", "rex", "rex.audit", "rex.audit.x",
         "other", "other.thing"]


def test_where_agrees_with_real_emits_for_ten_loggers(tmp_path):
    ini = write_ini(tmp_path / "logs.ini", DESIGN_ROUTES)
    store = logstore.configure(APP, ini, env={}, exe_dir=None)
    for logger in NAMES:
        for level in (logging.DEBUG, logging.INFO, logging.ERROR):
            for _, handler in store.handlers.values():
                handler.entries.clear()
            logging.getLogger(logger).log(level, "probe %s %s", logger, level)
            real = {n for n, (_, h) in store.handlers.items() if h.entries}
            predicted = {n for n, _ in store.where(logger, level)}
            assert real == predicted, (logger, level)
    assert {n for n, _ in store.where("kiko.bodies.x", "INFO")} == {"bodies"}
    assert {n for n, _ in store.where("kiko.web", "ERROR")} == {"app", "err"}
    assert store.where("other", "INFO") == []


def test_effective_routes_lists_every_logger(tmp_path):
    ini = write_ini(tmp_path / "logs.ini", DESIGN_ROUTES)
    rows = logstore.configure(APP, ini, env={}, exe_dir=None).routes()
    by_name = {r["logger"]: r for r in rows}
    assert rows[0]["logger"] == "root" and by_name["kiko.bodies"]["propagate"] is False
    assert by_name["kiko"]["to"] == ["app", "err"] and by_name["kiko"]["level"] == "inherit"


def test_paths_are_relative_to_the_ini_and_support_placeholders(tmp_path):
    text = ("[backend.app]\ntype = file\npath = logs/{logger}-{app}.log\n"
            "[logger.kiko]\nto = app\n[logger.kiko.long.name]\nto = app\n")
    cfg = cfgmod.parse_text(text, "x", tmp_path, "tapp")
    assert cfg.backends["app"].path == tmp_path / "logs" / "kiko-tapp.log"


def test_two_backends_may_not_share_one_path(tmp_path):
    text = "[backend.a]\ntype = file\npath = l/x.log\n[backend.b]\ntype = file\npath = l/x.log\n"
    with pytest.raises(logstore.LogConfigError, match="also used"):
        cfgmod.parse_text(text, "x", tmp_path)


# ---- env overrides -----------------------------------------------------------------------------------------

def test_env_route_and_level_override_the_file(tmp_path):
    text = mem_ini(**{"root": "level = WARNING; to = m1", "kiko": "to = m1",
                      "kiko.bodies": "level = INFO; to = m1; propagate = no"})
    ini = write_ini(tmp_path / "logs.ini", text)
    env = {"TAPP_LOG_ROUTE": "kiko.bodies=null;kiko=m2:DEBUG", "TAPP_LOG_LEVEL": "ERROR"}
    store = logstore.configure(APP, ini, env=env, exe_dir=None)
    assert store.config.routes["root"].level == logging.ERROR
    assert [n for n, _ in store.where("kiko.bodies", "INFO")] == ["null"]      # redirected, still no propagation
    assert [n for n, _ in store.where("kiko.web", "DEBUG")] == ["m2", "m1"]
    logging.getLogger("kiko.bodies").info("goes nowhere")
    logging.getLogger("kiko.web").debug("to m2 and m1")
    assert store.handlers["m1"][1].messages() == ["to m2 and m1"]
    assert store.handlers["m2"][1].messages() == ["to m2 and m1"]


def test_env_route_with_unknown_backend_is_skipped_with_a_warning(tmp_path, caplog):
    ini = write_ini(tmp_path / "logs.ini", mem_ini(root="to = m1"))
    with caplog.at_level(logging.WARNING):
        store = logstore.configure(APP, ini, env={"TAPP_LOG_ROUTE": "a=nosuch;b=m2"}, exe_dir=None)
    assert "nosuch" in caplog.text
    assert store.config.routes["b"].to == ("m2",) and "a" not in store.config.routes


# ---- bad config ----------------------------------------------------------------------------------------------

BAD = {
    "zero days": "[backend.x]\ntype = file\npath = a.log\nretention_days = 0\n",
    "too many days": "[backend.x]\ntype = file\npath = a.log\nretention_days = 99999\n",
    "zero mb": "[backend.x]\ntype = sqlite\npath = a.db\nmax_mb = 0\n",
    "unknown backend in route": "[logger.root]\nto = nosuch\n",
    "absolute path": "[backend.x]\ntype = file\npath = ABSOLUTE\n",
    "dotdot path": "[backend.x]\ntype = file\npath = ../a.log\n",
    "no path": "[backend.x]\ntype = sqlite\n",
    "bad type": "[backend.x]\ntype = carrier-pigeon\n",
    "bad level": "[logger.root]\nlevel = LOUD\n",
    "not an ini": "this is not an ini file\n",
    "duplicate section": "[logger.root]\nto = null\n[logger.root]\nto = null\n",
}


@pytest.mark.parametrize("name", sorted(BAD))
def test_bad_config_warns_and_the_program_still_logs(tmp_path, caplog, capsys, name):
    ini = write_ini(tmp_path / "logs.ini", BAD[name].replace("ABSOLUTE", (tmp_path / "a.log").as_posix()))
    with pytest.raises(logstore.LogConfigError):
        cfgmod.load_file(ini, APP)
    with caplog.at_level(logging.WARNING):
        store = logstore.configure(APP, ini, env={}, exe_dir=None)
    assert store.config.source == "" and "unusable" in caplog.text
    logging.getLogger("prog").error("still alive")
    assert "still alive" in capsys.readouterr().err


def test_absolute_path_is_fine_with_allow_absolute(tmp_path):
    target = (tmp_path / "abs" / "a.log").as_posix()
    text = f"[defaults]\nallow_absolute = yes\n[backend.x]\ntype = file\npath = {target}\n"
    assert cfgmod.parse_text(text, "x", tmp_path).backends["x"].path.as_posix() == target


def test_unknown_sections_and_keys_are_warnings_that_name_them(tmp_path):
    text = "[backend.x]\ntype = null\ncolour = red\n[wibble]\na = 1\n[logger.root]\nto = x\nspeed = 9\n"
    cfg = cfgmod.parse_text(text, "x", tmp_path)
    joined = " | ".join(cfg.warnings)
    assert "colour" in joined and "wibble" in joined and "speed" in joined


def test_library_defaults_fill_retention_and_cap():
    cfg = cfgmod.parse_text("[backend.x]\ntype = sqlite\npath = a.db\n[defaults]\nmax_mb = 99\n", "x", None)
    limits = logstore.limits_from(cfg.backends["x"].options)
    assert (limits.retention_days, limits.max_mb, limits.keep) == (7, 99, False)


# ---- reload (T15) --------------------------------------------------------------------------------------------

def test_edit_while_running_reroutes_and_keeps_unchanged_backends(tmp_path):
    ini = write_ini(tmp_path / "logs.ini", mem_ini(root="level = INFO; to = m1"))
    store = logstore.configure(APP, ini, env={}, exe_dir=None, poll_seconds=0)
    m1 = store.handlers["m1"][1]
    logging.getLogger("a").info("one")
    write_ini(ini, mem_ini(root="level = INFO; to = m2"), bump=1)
    logging.getLogger("a").info("two")        # the record itself triggers the poll
    logging.getLogger("a").info("three")
    assert m1.messages()[0] == "one" and "three" not in m1.messages()
    assert user(store, "m2")[-1] == "three"
    m2 = store.handlers["m2"][1]
    write_ini(ini, mem_ini(root="level = INFO; to = m2, m1"), bump=2)
    assert store.poll(force=True)
    assert store.handlers["m2"][1] is m2 and user(store, "m2")[-1] == "three"     # unchanged backend kept, history too
    assert store.handlers["m1"][1] is not m1                                      # m1 had left and came back: new


def test_invalid_edit_keeps_the_old_routing_and_warns_once(tmp_path, caplog):
    ini = write_ini(tmp_path / "logs.ini", mem_ini(root="level = INFO; to = m1"))
    store = logstore.configure(APP, ini, env={}, exe_dir=None, poll_seconds=0)
    write_ini(ini, "[logger.root]\nto = nosuch\n", bump=1)
    with caplog.at_level(logging.WARNING):
        assert store.poll(force=True) is False
        assert store.poll(force=True) is False
    assert caplog.text.count("keeping the running routing") == 1
    logging.getLogger("a").info("still routed")
    assert user(store, "m1")[-1] == "still routed"
    write_ini(ini, mem_ini(root="level = INFO; to = m2"), bump=2)
    assert store.poll(force=True) is True


def test_an_edit_that_cannot_be_built_keeps_logging_working(tmp_path, caplog, monkeypatch):
    ini = write_ini(tmp_path / "logs.ini", mem_ini(root="level = INFO; to = m1"))
    store = logstore.configure(APP, ini, env={}, exe_dir=None, poll_seconds=3600)    # only forced polls
    from kikolib.logstore import runtime
    real = runtime.MemoryBackend

    def broken(options, capacity=1000, tick=None):
        if capacity == 7:                                              # only the new edit asks for this
            raise RuntimeError("cannot build")
        return real(options, capacity, tick)

    new_text = mem_ini(root="level = INFO; to = m2").replace("[backend.m2]\ntype = memory\n",
                                                             "[backend.m2]\ntype = memory\ncapacity = 7\n")
    write_ini(ini, new_text, bump=1)
    monkeypatch.setattr(runtime, "MemoryBackend", broken)
    with caplog.at_level(logging.WARNING):
        assert store.poll(force=True) is False
        assert store.poll(force=True) is False
    monkeypatch.setattr(runtime, "MemoryBackend", real)
    assert caplog.text.count("cannot be applied") == 1
    assert store.config.routes["root"].to == ("m1",)                 # the old routing is back, on live handlers
    logging.getLogger("a").info("still logging")
    assert "still logging" in user(store, "m1")
    assert store.poll(force=True) is False                           # the failed edit is remembered: no rebuild churn
    write_ini(ini, new_text, bump=2)                                 # the file changes again (now buildable)
    assert store.poll(force=True) is True
    logging.getLogger("a").info("on the new one")
    assert "on the new one" in user(store, "m2")


def test_a_closed_store_never_rebuilds(tmp_path):
    ini = write_ini(tmp_path / "logs.ini", mem_ini(root="level = INFO; to = m1"))
    store = logstore.configure(APP, ini, env={}, exe_dir=None, poll_seconds=0)
    write_ini(ini, mem_ini(root="level = INFO; to = m2"), bump=1)
    store.close()
    assert store.poll(force=True) is False and store.handlers == {}


def test_a_huge_body_is_cut_before_it_is_masked_but_a_key_at_the_edge_still_is(tmp_path, monkeypatch):
    from kikolib.logstore import entry
    seen = []
    real = entry.redact
    monkeypatch.setattr(entry, "redact", lambda text: seen.append(len(text)) or real(text))
    opts = logstore.RecordOptions(body="full", body_max_kb=1)
    key = "sk-ant-api03-ABCDEFGHIJKLMNOP"
    rec = logging.getLogger("t").makeRecord("t", logging.INFO, __file__, 1, "m", (), None,
                                            extra={"body": "y" * 1000 + key + "y" * 5_000_000})
    built = entry.build_entry(rec, opts)
    assert max(seen) <= 1024 + entry.CUT_MARGIN                      # the 5 MB tail never reached the regexes
    assert "ABCDEF" not in built.body and built.body.endswith("bytes]") and "[truncated 5000" in built.body


@pytest.mark.parametrize("capacity", ["0", "-5", "many"])
def test_bad_memory_capacity_is_a_config_error(tmp_path, capacity):
    text = f"[backend.m]\ntype = memory\ncapacity = {capacity}\n"
    with pytest.raises(logstore.LogConfigError, match="capacity"):
        cfgmod.parse_text(text, "x", tmp_path)


def test_fallback_must_not_be_a_disk_backend(tmp_path):
    text = ("[backend.a]\ntype = file\npath = a.log\nfallback = b\n[backend.b]\ntype = sqlite\npath = b.db\n")
    with pytest.raises(logstore.LogConfigError, match="fallback"):
        cfgmod.parse_text(text, "x", tmp_path)


def test_async_and_archive_are_accepted_with_a_not_yet_warning(tmp_path):
    text = "[backend.a]\ntype = file\npath = a.log\nasync = yes\narchive = yes\n"
    joined = " ".join(cfgmod.parse_text(text, "x", tmp_path).warnings)
    assert "async = yes" in joined and "nothing is archived" in joined


def test_program_dir_is_none_without_a_script(monkeypatch, tmp_path):
    monkeypatch.setattr("sys.argv", ["-c"])
    assert cfgmod.program_dir() is None
    script = tmp_path / "prog.py"
    script.write_text("", encoding="utf-8")
    monkeypatch.setattr("sys.argv", [str(script)])
    assert cfgmod.program_dir() == tmp_path.resolve()


def test_deleted_file_keeps_the_running_routing(tmp_path):
    ini = write_ini(tmp_path / "logs.ini", mem_ini(root="level = INFO; to = m1"))
    store = logstore.configure(APP, ini, env={}, exe_dir=None, poll_seconds=0)
    ini.unlink()
    assert store.poll(force=True) is False and "m1" in store.handlers


def test_poll_is_throttled(tmp_path):
    ini = write_ini(tmp_path / "logs.ini", mem_ini(root="level = INFO; to = m1"))
    store = logstore.configure(APP, ini, env={}, exe_dir=None, poll_seconds=3600)
    write_ini(ini, mem_ini(root="level = INFO; to = m2"), bump=1)
    assert store.poll() is False             # inside the interval
    assert store.poll(force=True) is True


def test_configure_twice_replaces_the_first_configuration(tmp_path):
    ini = write_ini(tmp_path / "logs.ini", mem_ini(a="to = m1"))
    first = logstore.configure(APP, ini, env={}, exe_dir=None)
    second = logstore.configure(APP, ini, env={}, exe_dir=None)
    logging.getLogger("a").error("once")
    assert second.handlers["m1"][1].messages() == ["once"] and first.handlers == {}
    logger_handlers = [h for h in logging.getLogger("a").handlers if getattr(h, "logstore_owned", False)]
    assert len(logger_handlers) == 1


def test_shutdown_detaches_every_logger(tmp_path):
    ini = write_ini(tmp_path / "logs.ini", mem_ini(a="to = m1; propagate = no; level = DEBUG"))
    logstore.configure(APP, ini, env={}, exe_dir=None)
    logstore.shutdown()
    logger = logging.getLogger("a")
    assert logger.handlers == [] and logger.propagate is True and logger.level == logging.NOTSET


def test_configure_text_is_stable_for_the_documented_example():
    example = textwrap.dedent("""\
        [defaults]
        retention_days = 7
        max_mb = 256
        [backend.audit]
        type = file
        format = jsonl
        path = audit/rex-audit.jsonl
        keep = yes
        [archive]
        dir = archive
        every = week
        retention_days = 180
        max_mb = 2048
        [logger.rex.audit]
        to = audit
        propagate = no
        """)
    cfg = cfgmod.parse_text(example, "x", None)
    assert cfg.backends["audit"].opt("keep") == "yes" and cfg.archive["every"] == "week"
    assert cfg.warnings == []
