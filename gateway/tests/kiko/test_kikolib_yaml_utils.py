# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: claude-opus-5-5
"""kikolib.yaml_utils: round trips, LiteLLM config shapes, block scalars, edge cases, hostile input, and parity
with kiko_lite.yaml_lite (its own test inputs) and the kiko_lite exchange writer. PyYAML (test-only) is the
reference where installed; those tests skip without it."""
import ast
import math
import sys
import time
from pathlib import Path

import pytest

from kikolib import yaml_utils as yu
from kikolib.yaml_utils import YAMLError
from kiko_lite import exchange, yaml_lite

from .test_kiko_models_keys_ping_exchange import mkdb  # a database filled with typical models

GATEWAY = Path(__file__).resolve().parents[2]

LITELLM = """# LiteLLM proxy config
model_list:
  - model_name: gemini-flash          # alias
    litellm_params:
      model: gemini/gemini-3.8-flash
      api_key: os.environ/GEMINI_API_KEY
      timeout: 600
      rpm: 1_000
    model_info: {mode: chat, max_tokens: 8192, input_cost_per_token: 1.5e-07}
  - model_name: "local llama"
    litellm_params:
      model: openai/llama-3
      api_base: http://127.0.0.1:8080/v1
      api_key: "none"
      extra_headers: {X-Title: kiko}
litellm_settings:
  drop_params: true
  num_retries: 2
  fallbacks: [{gemini-flash: ["local llama"]}]
  success_callback: []
router_settings:
  routing_strategy: simple-shuffle
  timeout: 30.5
general_settings:
  master_key: os.environ/LITELLM_MASTER_KEY
  alerting: null
environment_variables:
  NO_PROXY: "localhost,127.0.0.1"
"""

ROUND_TRIP = [
    None, True, 0, -7, 3.25, 1e20, 1.5e-07, "", "plain", {}, [],
    {"a": 1, "b": [1, 2, {"c": None}], "d": {"e": {"f": "g"}}},
    [[1, [2, [3]]], {"k": []}, {"k": {}}, [{}], [[]]],
    {"s": ["yes", "no", "on", "null", "~", "1:30", "0x1F", "007", "1e3", ".inf", "true", "- x", "a: b", "a #b",
           "#c", "'q'", '"dq"', "x:", " lead", "trail ", "multi\nline\n", "tab\there", "back\\slash", "{x}", "[y]",
           "&anchor", "*alias", "!tag", "|", ">", "%", "@", "`", "---", "...", "?", "-", "日本語", "emoji \U0001F600",
           "nel \x85", "ls \u2028 ps \u2029", "ctrl \x00\x07\x1b\x7f", "bom \ufeff", "2026-11-29", "12:30:00"]},
    {"key with spaces": 1, "k:colon": 2, "": 3, "yes": 4, "null": 5, 7: "int key", 1.5: "float key", True: "bool",
     None: "none key", "url": "https://a.b/c:d?x=1#frag"},
]


def _same(a, b):
    """Equality that also checks types (1 != True, 1 != 1.0) and treats NaN as equal to NaN."""
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return list(a) == list(b) and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


# ---- round trips ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("obj", ROUND_TRIP, ids=range(len(ROUND_TRIP)))
def test_round_trip(obj):
    text = yu.dump(obj)
    assert text.endswith("\n")
    assert _same(yu.load(text), obj), text


@pytest.mark.parametrize("obj", ROUND_TRIP, ids=range(len(ROUND_TRIP)))
def test_dump_reads_back_with_pyyaml(obj):
    yaml = pytest.importorskip("yaml")
    assert _same(yaml.safe_load(yu.dump(obj)), obj)


def test_round_trip_tuples_inf_nan_and_comments():
    text = yu.dump({"t": (1, (2, 3)), "inf": float("inf"), "ninf": float("-inf"), "nan": float("nan")},
                   comments=["first", "second\nthird", ""])
    assert text.startswith("# first\n# second\n# third\n#\n")
    back = yu.load(text)
    assert back["t"] == [1, [2, 3]] and back["inf"] == math.inf and back["ninf"] == -math.inf
    assert math.isnan(back["nan"])


def test_dump_keeps_order_and_is_block_style():
    assert yu.dump({"z": 1, "a": {"m": [1, {"x": 2, "y": 3}]}}) == "z: 1\na:\n  m:\n    - 1\n    - x: 2\n      y: 3\n"


def test_dump_refuses_other_types_and_cycles():
    with pytest.raises(TypeError):
        yu.dump({"a": object()})
    with pytest.raises(TypeError):
        yu.dump({"a": {1, 2}})
    with pytest.raises(TypeError):
        yu.dump({(1, 2): "tuple key"})
    loop = []
    loop.append(loop)
    with pytest.raises(YAMLError):
        yu.dump(loop)
    with pytest.raises(YAMLError):
        yu.dump([[[1]]], max_depth=1)


# ---- LiteLLM config shapes --------------------------------------------------------------------------------------

def test_litellm_config_shape():
    conf = yu.load(LITELLM)
    first, second = conf["model_list"]
    assert first["litellm_params"] == {"model": "gemini/gemini-3.8-flash", "api_key": "os.environ/GEMINI_API_KEY",
                                       "timeout": 600, "rpm": 1000}
    assert first["model_info"]["input_cost_per_token"] == 1.5e-07
    assert second["model_name"] == "local llama" and second["litellm_params"]["api_key"] == "none"
    assert conf["litellm_settings"]["fallbacks"] == [{"gemini-flash": ["local llama"]}]
    assert conf["litellm_settings"]["success_callback"] == []
    assert conf["router_settings"]["timeout"] == 30.5 and conf["general_settings"]["alerting"] is None
    assert _same(yu.load(yu.dump(conf)), conf)


def test_litellm_config_matches_pyyaml():
    yaml = pytest.importorskip("yaml")
    assert _same(yu.load(LITELLM), yaml.safe_load(LITELLM))


@pytest.mark.parametrize("name", ["kiko-config.yaml", "kiko-sample.yaml"])
def test_repo_litellm_files(name):
    text = (GATEWAY / name).read_text(encoding="utf-8")
    assert _same(yu.load(text), yaml_lite.load(text))


# the exchange writer's value range: finite numbers, str keys; an empty top-level {} / [] it writes as nothing
# (reads back as None), yaml_utils writes "{}" / "[]"
_EXCHANGE = [o for o in ROUND_TRIP[:-3] if o not in ({}, [])] + [yu.load(LITELLM)]


@pytest.mark.parametrize("obj", _EXCHANGE, ids=range(len(_EXCHANGE)))
def test_dump_matches_exchange_writer(obj):
    """Same bytes as kiko_lite.exchange.dump_yaml (the LiteLLM / kiko YAML export) for its value range."""
    assert yu.dump(obj, comments=["head", "LiteLLM"]) == exchange.dump_yaml(obj, ["head", "LiteLLM"])


@pytest.mark.parametrize("fmt", ["litellm", "yaml"])
def test_real_exports_read_the_same(tmp_path, fmt):
    """The kiko LiteLLM and kiko YAML exports of a filled database: yaml_utils reads what yaml_lite reads."""
    d = mkdb(tmp_path)
    text = exchange.export(d.models(), fmt, classes=d.classes(), custom={"acme"}).decode("utf-8")
    conf = yu.load(text)
    assert _same(conf, yaml_lite.load(text))
    assert len(conf["model_list"] if fmt == "litellm" else conf["kiko_models"]["models"]) >= 4
    assert yu.dump(conf) == exchange.dump_yaml(conf)


# ---- block scalars and edge cases -------------------------------------------------------------------------------

BLOCKS = [
    "a: |\n  text\n", "a: >\n  text\n", "a: |-\n  x\n  y\n\n", "a: |+\n  x\n\n\nb: 1\n",
    "a: >\n  one\n  two\n\n  three\n    more\n  four\n", "- |\n  a\n  b\n- >-\n  c\n  d\n",
    "k:\n  - name: x\n    text: |\n      line1\n\n      # not a comment\n    after: 1\n",
    "a: |\n  x", "a: |+\n  x", "a: |\n\n  x\n", "|\n x\n", "a: |\nb: 1\n", "a: |+\n\n\nb: 1\n",
    "a: >\n\n  x\n  y\n\n\n", "a: >+\n  x\n   y\n  z\n", "a: | # comment\n  x: y #z\n  - w\n", "a: >-\n  x\n\n\n  y\n",
    "prompt: |\n  You are a helpful assistant.\n    Indented line.\n  Last line.\nnext: 2\n",
]

EDGES = [
    "\ufeffa: 1\n", "a: 1\r\nb:\r\n  - x\r\n", "a: 1\rb: 2\r", "x: 'it''s'\ny: \"\\u00e9\\x41\\U0001F600\\L\"\n",
    "a: 1\na: 2\n", "'a: b': 1\n\"c #d\": 2\n", "k: v # c\n# full\n  # indented\n", "- - - x\n    - y\n  - z\n",
    "a:\n- 1\n- 2\nb: 3\n", "n: 123456789012345678901234567890\n", "f: -1.5e+3\ni: +12\no: 0o17\n",
    "u: 日本語\nv: \"tab\\tq\"\n", "e: ''\nd: \"\"\n", "a: [ ]\nb: { }\nc: [a, [b, {c: d}]]\n", "a: [1, 2,]\n",
]

# where a "#" starts a comment: a quote opens a quoted scalar only where a scalar starts (audit finding 4)
COMMENTS = [
    'k: x "a # b\n', "k: x 'a # b\n", 'k: "a # b" # c\n', '- "a # b"\n', 'k: ["a # b", c] # d\n',
    'k: {a: "x # y"} # z\n', 'k: a, "b # c\n', "k: a:b # c\n", "k: x#y\n", "k: it's # x\n", "k: \"it's\" # x\n",
    "k: 'q\\' # x\n", 'k: x - "y # z\n', '- - "a # b"\n', "k: -x\n", "k: ?x\n", "k: :x\n", "k: 'a''b # c' # d\n",
]


@pytest.mark.parametrize("text", COMMENTS)
def test_comments_and_quotes_match_pyyaml(text):
    yaml = pytest.importorskip("yaml")
    assert _same(yu.load(text), yaml.safe_load(text)), repr(text)


def test_comment_scan_without_pyyaml():
    assert yu.load('k: x "a # b\n') == {"k": 'x "a'} and yu.load('k: ["a # b", c] # d\n') == {"k": ["a # b", "c"]}


def test_documented_divergences_from_pyyaml():
    """PyYAML makes a date, 90 and {'x': None} / 'x' of these; yaml_utils keeps text or refuses."""
    assert yu.load("d: 2026-11-29\nt: 1:30\n") == {"d": "2026-11-29", "t": "1:30"}
    for text in ("? x\n", 'k: "x"#y\n'):
        with pytest.raises(YAMLError):
            yu.load(text)


@pytest.mark.parametrize("text", BLOCKS + EDGES)
def test_matches_pyyaml(text):
    yaml = pytest.importorskip("yaml")
    assert _same(yu.load(text), yaml.safe_load(text)), repr(text)


def test_block_scalar_values():
    assert yu.load("a: |\n  l1\n  l2\nb: >-\n  f1\n  f2\n") == {"a": "l1\nl2\n", "b": "f1 f2"}
    assert yu.load("- |+\n  keep\n\n") == ["keep\n\n"]


@pytest.mark.parametrize("text,line", [
    ("a: |2\n  x\n", 1), ("a: >-1\n x\n", 1), ("a: |x\n", 1), ("a: [1,\n  2]\n", 1), ("a: \"open\n  more\"\n", 1),
    ("a: 1\n b: 2\n", 2), ("a: \"\\q\"\n", 1), ("a: \"\\x4\"\n", 1), ("{[1]: 2}\n", 1), ("a: !!python/object x\n", 1),
    ("a: x\0y\n", 1), ("a: 1\nb: x\x85y\n", 2), ("a: 1\n\nc: \u2028\n", 3), ("--- |\n x\n", 1),
    ("a: 1\nk: - x\n", 2), ("k: ? x\n", 1), ("k: -\n", 1), ("k: ,a\n", 1), ("k: ]a\n", 1), ("k: }a\n", 1),
    (",a: 1\n", 1), ("- ,x\n", 1), ("k: [a, ]b]\n", 1),
])
def test_errors_carry_the_line(text, line):
    with pytest.raises(YAMLError) as ei:
        yu.load(text)
    assert ei.value.line == line and f"line {line}:" in str(ei.value)


def test_empty_documents_and_types():
    assert yu.load("") is None and yu.load("# c\n\n") is None and yu.load("---\n") is None
    with pytest.raises(TypeError):
        yu.load(b"a: 1")
    assert issubclass(YAMLError, ValueError)


# ---- hostile input ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "[" * 100000, "{a: " * 5000, "- " * 5000 + "x\n",
    "".join(" " * i + f"k{i}:\n" for i in range(200)) + " " * 200 + "v\n",
    "a:\n" + "".join("  " * (i + 1) + "- \n" for i in range(300)),
], ids=["flow-seq", "flow-map", "dashes", "mappings", "nested-seq"])
def test_deep_nesting_is_refused(text):
    with pytest.raises(YAMLError) as ei:
        yu.load(text)
    assert "nested too deeply" in str(ei.value)


def test_depth_limit_is_adjustable():
    assert yu.load("[[[[1]]]]", max_depth=5) == [[[[1]]]]
    with pytest.raises(YAMLError):
        yu.load("[[[[1]]]]", max_depth=3)
    deep = "x"
    for _ in range(60):
        deep = "[" + deep + "]"
    assert yu.load(deep) is not None  # 60 < MAX_DEPTH


def test_size_limit():
    with pytest.raises(YAMLError, match="larger than"):
        yu.load("a: " + "x" * yu.MAX_CHARS)
    with pytest.raises(YAMLError, match="larger than 10 characters"):
        yu.load("a: 12345678901", max_chars=10)


def _fit(prefix, unit, suffix="", size=None):
    """prefix + unit repeated + suffix, as close to ``size`` (default MAX_CHARS) characters as it gets."""
    size = size or yu.MAX_CHARS
    return prefix + unit * ((size - len(prefix) - len(suffix)) // len(unit)) + suffix


# inputs at the size limit; the first group was quadratic before the 0.3.2 audit fixes (per-item tail copies in
# flow collections, per-dash slicing when looking for a block scalar header)
HOSTILE = {
    "flow-short-items": ("k: [", "a,", "a]"), "flow-hash-items": ("k: [", "'#',", "a]"),
    "flow-map-items": ("k: {", "a: 1, ", "b: 2}"), "dashes": ("", "- ", "x"), "dashes-block": ("", "- ", "|"),
    "dashes-key-block": ("", "- ", "k: |"),
    "flow-long-items": ("k: [", "a" * 999 + ",", "a]"), "quoted-long": ('a: "', "x # ", '"'),
    "single-pairs": ("a: '", "''", "'"), "dq-escapes": ('a: "', "\\n", '"'), "plain-long": ("a: ", "x #"),
    "digits": ("a: ", "9"), "lines": ("", "k: v\n"), "seq-lines": ("", "- v\n"), "comments": ("", "# c\n"),
    "block-scalar": ("a: |\n", "  text # not a comment\n"), "deep-flow": ("", "["), "deep-map": ("", "{a: "),
}
QUADRATIC_BEFORE = ("flow-short-items", "dashes", "dashes-block")


def _timed(text):
    start = time.monotonic()
    try:
        yu.load(text)
    except YAMLError:
        pass
    return time.monotonic() - start


@pytest.mark.parametrize("name", sorted(HOSTILE))
def test_hostile_input_at_the_size_limit_takes_under_a_second(name):
    text = _fit(*HOSTILE[name])
    assert yu.MAX_CHARS - 1000 < len(text) <= yu.MAX_CHARS
    assert min(_timed(text) for _ in range(3)) < 1.0


@pytest.mark.parametrize("name", QUADRATIC_BEFORE)
def test_formerly_quadratic_cases_grow_linearly(name):
    small = min(_timed(_fit(*HOSTILE[name], size=yu.MAX_CHARS // 4)) for _ in range(3))
    large = min(_timed(_fit(*HOSTILE[name])) for _ in range(3))
    assert large < 8 * small + 0.05, (small, large)  # linear: about 4x; quadratic: about 16x


def test_colliding_integer_keys_are_refused():
    huge = sys.hash_info.modulus  # every multiple has the same hash: a dict of them is quadratic
    text = "".join(f"{k * huge}: 1\n" for k in range(1, 5000))
    start = time.monotonic()
    with pytest.raises(YAMLError, match="integer key too large") as ei:
        yu.load(text)
    assert ei.value.line == 1 and time.monotonic() - start < 1.0
    with pytest.raises(YAMLError, match="integer key too large"):
        yu.load(f"{{{huge}: 1}}")
    assert yu.load(f"{huge - 1}: 1\n'{huge}': 2\n") == {huge - 1: 1, str(huge): 2}


def test_values_survive_at_the_size_limit():
    big = "a: " + "x" * (yu.MAX_CHARS - 10)
    assert len(yu.load(big)["a"]) == yu.MAX_CHARS - 10
    assert yu.load('a: "' + "\\n" * 60000 + '"\n')["a"] == "\n" * 60000
    assert yu.load("a: " + "9" * 100000 + "\n")["a"] == "9" * 100000  # too many digits for int(): stays text


def test_dump_of_long_strings():
    for s in ("x" * (yu.MAX_CHARS + 10), "word " * 300, "a" * 1025):
        start = time.monotonic()
        text = yu.dump({"a": s})
        assert time.monotonic() - start < 1.0
        assert text.startswith('a: "')  # longer than the plain-probe limit: quoted
        assert yu.load(text, max_chars=len(text)) == {"a": s}
    assert yu.dump({"a": "a" * 1024}) == "a: " + "a" * 1024 + "\n"


@pytest.mark.parametrize("text", [
    "a: &x [1, 2]\nb: *x\n",                                 # aliases: no billion laughs
    "a: !!python/object/apply:os.system ['echo hi']\n",      # tags: no object construction
    "!!binary aGk=\n", "%YAML 1.1\n---\na: 1\n", "? complex\n: key\n", "a: 1\n---\nb: 2\n",
])
def test_dangerous_features_are_refused(text):
    with pytest.raises(YAMLError):
        yu.load(text)


# ---- parity with kiko_lite.yaml_lite on its own test inputs -----------------------------------------------------

def _yaml_lite_test_inputs():
    """SAMPLES and the (text, line) error cases of tests/kiko/test_yaml_lite.py, read without importing it."""
    tree = ast.parse((Path(__file__).parent / "test_yaml_lite.py").read_text(encoding="utf-8"))
    samples, errors = None, None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "SAMPLES":
            samples = ast.literal_eval(node.value)
        if isinstance(node, ast.FunctionDef) and node.name == "test_unsupported_raises_with_line":
            errors = ast.literal_eval(node.decorator_list[0].args[1])
    assert samples and errors
    return samples, errors


_SAMPLES, _ERRORS = _yaml_lite_test_inputs()
_NOW_SUPPORTED = {"a: |\n  text\n": {"a": "text\n"}, "a: >\n  text\n": {"a": "text\n"}}  # block scalars


@pytest.mark.parametrize("text", _SAMPLES)
def test_parity_with_yaml_lite(text):
    assert _same(yu.load(text), yaml_lite.load(text))


@pytest.mark.parametrize("text,line", _ERRORS)
def test_parity_with_yaml_lite_errors(text, line):
    if text in _NOW_SUPPORTED:
        assert yu.load(text) == _NOW_SUPPORTED[text]
        return
    with pytest.raises(yaml_lite.YamlError):
        yaml_lite.load(text)
    with pytest.raises(YAMLError) as ei:
        yu.load(text)
    assert ei.value.line == line
