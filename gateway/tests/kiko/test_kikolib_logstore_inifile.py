# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kikolib.logstore line-preserving ini writer: comments and order survive, bad edits are refused."""
import pytest

from kikolib.logstore import LogConfigError, inifile
from kikolib.logstore import config as cfgmod

SAMPLE = """# my logs - top comment
[defaults]
max_mb = 99

# bodies go here
[backend.b]
type = sqlite
path = logs.db
retention_days = 30

[logger.root]
# the root route
level = INFO
to = b
"""


def lines(text):
    return text.split("\n")


def test_set_key_changes_only_its_own_line():
    new = inifile.set_key(SAMPLE, "backend.b", "retention_days", "14")
    old_l, new_l = lines(SAMPLE), lines(new)
    assert len(old_l) == len(new_l)
    assert [(a, b) for a, b in zip(old_l, new_l) if a != b] == [("retention_days = 30", "retention_days = 14")]


def test_a_new_key_goes_to_the_end_of_its_section_and_a_new_section_to_the_end_of_the_file():
    new = inifile.set_key(SAMPLE, "backend.b", "max_mb", "5")
    assert "retention_days = 30\nmax_mb = 5\n\n[logger.root]" in new
    added = inifile.add_section(SAMPLE, "logger.kiko", {"to": "b", "level": "DEBUG"})
    assert added.startswith(SAMPLE.rstrip("\n")) and added.endswith("\n[logger.kiko]\nto = b\nlevel = DEBUG\n")
    assert inifile.set_key(SAMPLE, "backend.x", "type", "null").endswith("[backend.x]\ntype = null\n")


def test_comments_and_order_survive_a_series_of_edits():
    text = inifile.set_key(SAMPLE, "defaults", "max_mb", "50")
    text = inifile.set_key(text, "logger.root", "level", "WARNING")
    text = inifile.add_section(text, "backend.n", {"type": "null"})
    text = inifile.remove_key(text, "backend.b", "retention_days")
    for comment in ("# my logs - top comment", "# bodies go here", "# the root route"):
        assert comment in text
    order = [text.index(h) for h in ("[defaults]", "[backend.b]", "[logger.root]", "[backend.n]")]
    assert order == sorted(order) and "retention_days" not in text
    cfgmod.parse_text(text, "x", None)


def test_remove_section_keeps_the_comments_of_its_neighbours():
    new = inifile.remove_section(SAMPLE, "backend.b")
    assert "[backend.b]" not in new and "logs.db" not in new
    assert "# bodies go here" in new and "# the root route" in new and "[logger.root]" in new


def test_crlf_files_stay_crlf_and_continuations_go_with_the_old_value():
    crlf = SAMPLE.replace("\n", "\r\n")
    new = inifile.set_key(crlf, "backend.b", "path", "other.db")
    assert "\r\n" in new and "\n" not in new.replace("\r\n", "") and "path = other.db" in new
    multi = "[backend.b]\ntype = sqlite\npath = a.db\n  continued\nmax_mb = 5\n"
    assert inifile.set_key(multi, "backend.b", "path", "z.db") == "[backend.b]\ntype = sqlite\npath = z.db\nmax_mb = 5\n"


def test_a_valid_edit_is_written_atomically_with_a_backup(tmp_path):
    ini = tmp_path / "logs.ini"
    ini.write_text(SAMPLE, encoding="utf-8", newline="\n")
    cfg = inifile.edit_file(ini, lambda t: inifile.set_key(t, "backend.b", "retention_days", "14"))
    assert cfg.backends["b"].opt("retention_days") == "14"
    assert (tmp_path / "logs.ini.bak").read_text(encoding="utf-8") == SAMPLE
    assert "retention_days = 14" in ini.read_text(encoding="utf-8")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["logs.ini", "logs.ini.bak"]      # no temp file left


@pytest.mark.parametrize("edit", [
    lambda t: inifile.set_key(t, "backend.b", "max_mb", "0"),
    lambda t: inifile.set_key(t, "logger.root", "to", "nosuch"),
    lambda t: inifile.set_key(t, "backend.b", "type", "pigeon"),
    lambda t: inifile.add_section(t, "backend.dup", {"type": "file", "path": "logs.db"}),
])
def test_a_bad_edit_is_refused_and_the_file_is_untouched(tmp_path, edit):
    ini = tmp_path / "logs.ini"
    ini.write_text(SAMPLE, encoding="utf-8", newline="\n")
    before = ini.read_bytes()
    with pytest.raises(LogConfigError):
        inifile.edit_file(ini, edit)
    assert ini.read_bytes() == before and not (tmp_path / "logs.ini.bak").exists()
    assert [p.name for p in tmp_path.iterdir()] == ["logs.ini"]
