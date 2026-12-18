# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""The subcommands of ``kiko`` (argparse), one function per group; ``cli.build_parser`` calls them in order.

``c`` is the ``cli`` module: the command functions and choices are looked up there when the parser is built.
"""
from __future__ import annotations

from typing import Any

from . import logmigrate, purge


def parsers_setup(add: Any, c: Any) -> None:
    """serve, config, import."""
    s = add("serve", c.cmd_serve, "run the server (needs MASTER_KEY in env or keystore, or --no-auth)")
    s.add_argument("--no-auth", action="store_true",
                   help="home mode: accept requests without a client key (also env KIKO_AUTH=none); trusted LAN only")
    s.add_argument("--host", default=None, help=f"bind address (default: [proxy] host of {c.kconfig.TOML_NAME}, now {c.kconfig.proxy_host()})")
    s.add_argument("--port", type=int, default=None, help=f"port (default: [proxy] port or base_port of {c.kconfig.TOML_NAME}, now {c.kconfig.proxy_port()})")
    s.add_argument("--upstream-timeout", default=None, metavar="SECONDS",
                   help="seconds to wait on a model for the first byte and between chunks (default: [proxy] "
                        f"upstream_timeout of {c.kconfig.TOML_NAME}, now {c.kconfig.value('proxy.upstream_timeout'):g}); "
                        "a model's own timeout wins")
    s.add_argument("--rss-limit-mb", type=float, default=None, metavar="MB",
                   help="restart gracefully (exit code 75, for systemd Restart=on-failure) when the process "
                        "memory passes MB; default: no limit")
    s = add("config", c.cmd_config, "show the resolved paths, hosts, ports and settings (never a secret)")
    s.add_argument("--json", action="store_true", help="machine readable (one key per line; for scripts, units, trays)")
    s.add_argument("--get", metavar="KEY", help="print only the value of one top-level key, e.g. proxy_port")
    s = add("import", c.cmd_import, "import an old kiko.yaml once (models, aliases, settings; keys -> keystore)")
    s.add_argument("yaml")
    s.add_argument("--dry-run", action="store_true", help="print the plan, write nothing")


def parsers_add_model(add: Any, c: Any) -> None:
    """add-model."""
    s = add("add-model", c.cmd_add_model, "add or update a model")
    s.add_argument("alias")
    s.add_argument("--provider", metavar="PROVIDER/ID", help="e.g. gemini/gemini-3.8-flash (old form; or --backend)")
    s.add_argument("--api-key-env", metavar="NAME", help="NAME of the API key (not the key); with --provider")
    s.add_argument("--backend", metavar="NAME", help="v13: the backend (see backends); with --upstream")
    s.add_argument("--upstream", metavar="ID", help="v13: the model id sent to the backend")
    s.add_argument("--key-ref", dest="key_ref", metavar="REF", help="v13 with --backend: override the backend's key")
    s.add_argument("--api-base", metavar="URL",
                   help=f"own API base (https); refused for {c.ptable.fixed_base_hint()}, whose base kiko fixes")
    s.add_argument("--class", dest="model_class", type=c._class, default=None, metavar="CLASS",
                   help="the PRIMARY class from list-classes (default: the first --role, else SONNET)")
    s.add_argument("--role", metavar="A,B,C",
                   help="all classes (roles) the model serves, comma separated, e.g. OPUS,CODER,EYES; the primary "
                        "(--class, else the first one) is always included; a model keeps at least one role; "
                        "kept when omitted")
    s.add_argument("--display-name", metavar="TEXT",
                   help="human name for the catalog export, e.g. \"Anthropic Opus 5.5\" (kept when omitted; empty clears)")
    s.add_argument("--priority", type=int, default=100)
    s.add_argument("--price-in", type=float, metavar="USD_PER_MTOK")
    s.add_argument("--price-out", type=float, metavar="USD_PER_MTOK")
    s.add_argument("--price-cache", type=float, metavar="USD_PER_MTOK", help="cache-read price")
    s.add_argument("--thinking", choices=c.THINKING_MODES,
                   help="OpenAI-compatible models: off = send chat_template_kwargs enable_thinking=false, on = true, "
                        "off-prompt = add a /no_think system line, default = send nothing (kept when omitted)")
    s.add_argument("--timeout", metavar="SECONDS",
                   help="upstream timeout of this model in seconds (first byte, then idle between chunks; for slow "
                        "free models); 0 or 'default' = use [proxy] upstream_timeout (kept when omitted)")
    s.add_argument("--context-window", type=int, metavar="TOKENS",
                   help="context window of the model in tokens (kept when omitted; unknown = not set)")
    s.add_argument("--max-output", type=int, metavar="TOKENS",
                   help="largest answer of the model in tokens (kept when omitted; unknown = not set)")
    s.add_argument("--toolshim", choices=c.TOOLSHIM_MODES,
                   help="on = turn a tool call the model wrote as text into a real tool call; off = leave answers "
                        "alone (kept when omitted)")


def parsers_backends(add: Any, c: Any) -> None:
    """v13 backends, accounts, launchers, key move."""
    add("backends", c.cmd_backends, "list backends (name, kind, profile, models, status, base)")
    s = add("add-backend", c.cmd_add_backend, "add or update a backend (a routing prefix <backend>/<model>)")
    s.add_argument("name")
    s.add_argument("--from-catalogue", action="store_true", help="start from the catalogue defaults (e.g. "
                   "claude-personal, opencode, openrouter)")
    s.add_argument("--kind", choices=("provider", "openai_compat", "local_proxy", "cli_gateway"))
    s.add_argument("--base-url", dest="base_url", metavar="URL")
    s.add_argument("--key-ref", dest="key_ref", metavar="REF", help="NAME, env:NAME, keystore:NAME or /<profile>/NAME")
    s.add_argument("--profile", choices=("WORK", "PERSONAL", "FREE"))
    s.add_argument("--launcher", choices=("cgw",))
    s.add_argument("--port", type=int)
    s.add_argument("--config-dir", dest="config_dir", metavar="sessions",
                   help="'sessions' = <home>/sessions/<name> (the only allowed folder); empty = the CLI default")
    s.add_argument("--vendor", choices=("anthropic",))
    s.add_argument("--note")
    for flag in ("confidential-ok", "allow-env-keys", "managed", "autostart", "enabled"):
        s.add_argument(f"--{flag}", dest=flag.replace("-", "_"), choices=("0", "1"))
    for name, fn in (("start-backend", lambda a: c._backend_action(a, "start")),
                     ("stop-backend", lambda a: c._backend_action(a, "stop"))):
        s = add(name, fn, f"{name.split('-')[0]} a managed backend in the running kiko")
        s.add_argument("name")
    s = add("account", c.cmd_account, "show the active accounts, or switch: account anthropic claude-personal")
    s.add_argument("vendor", nargs="?")
    s.add_argument("backend", nargs="?")
    s = add("account-launchers", c.cmd_account_launchers, "write the claude-personal launchers (.cmd and sh)")
    s.add_argument("--dir", metavar="DIR", help="where to write them (default: next to the kiko tools)")
    add("move-keys", c.cmd_move_keys, "copy path-referenced keys from the old keystore target to profile folders")


def parsers_catalog(add: Any, c: Any) -> None:
    """providers, models listing, catalog XML, classes."""
    add("list-providers", c.cmd_list_providers, "list providers (name, API base, key name, models using it)")
    s = add("add-provider", c.cmd_add_provider, "add or update a provider offered by the web form")
    s.add_argument("name", help="lower case, e.g. gemini; becomes the PROVIDER/ prefix of a model")
    s.add_argument("--api-base", required=True, metavar="URL", help="default API base (https)")
    s.add_argument("--api-key-env", required=True, metavar="NAME", help="NAME of the API key (not the key)")
    s = add("delete-provider", c.cmd_delete_provider, "delete a provider no model uses")
    s.add_argument("name")
    add("list-models", c.cmd_list_models, "list models, aliases and settings")
    s = add("export-models", c.cmd_export_models, "write the model catalog as XML (key names only, no key values)")
    s.add_argument("--xml", action="store_true", help="XML format (docs/schema/kiko-models.xsd)")
    s.add_argument("--out", metavar="FILE", help="write to FILE instead of stdout")
    s = add("import-models", c.cmd_import_models,
            "upsert models from a catalog XML file (all or nothing; new models start disabled)")
    s.add_argument("--xml", metavar="FILE", required=True, help="catalog file written by export-models --xml")
    s.add_argument("--dry-run", action="store_true", help="show what would be added / changed, write nothing")
    s.add_argument("--allow-retarget", action="store_true",
                   help="also re-point existing models (name, key or api_base changed); they are left disabled")
    add("list-classes", c.cmd_list_classes, "list model classes (name, keyword, role, enabled models)")
    s = add("add-class", c.cmd_add_class, "add a model class (detected by KEYWORD in the requested model name)")
    s.add_argument("name", help="upper-case, e.g. VOICE")
    s.add_argument("--keyword", required=True, help="lower-case text looked for in the requested model name")
    s.add_argument("--role", default="", help="what the class is for")


def parsers_model_settings(add: Any, c: Any) -> None:
    """per-model switches, aliases, settings, fix-key, costs, doctor."""
    for name in ("enable", "disable", "delete"):
        s = add(f"{name}-model", lambda a, n=name: c._change(a, n), f"{name} a model")
        s.add_argument("alias")
    s = add("set-thinking", c.cmd_set_thinking, "set a model's thinking switch (default sends nothing)")
    s.add_argument("alias")
    s.add_argument("mode", choices=c.THINKING_MODES)
    s = add("set-toolshim", c.cmd_set_toolshim, "set a model's toolshim (on = parse text tool calls; default off)")
    s.add_argument("alias")
    s.add_argument("mode", choices=c.TOOLSHIM_MODES)
    s = add("set-timeout", c.cmd_set_timeout, "set a model's upstream timeout (default = the global timeout)")
    s.add_argument("alias")
    s.add_argument("seconds", metavar="SECONDS|default", help="e.g. 600; 0 or default clears it")
    s = add("add-alias", c.cmd_add_alias, "route client model names matching GLOB to a model alias")
    s.add_argument("glob")
    s.add_argument("target")
    s = add("delete-alias", c.cmd_delete_alias, "remove an alias glob")
    s.add_argument("glob")
    s = add("set-setting", c.cmd_set_setting, f"set one of: {', '.join(c.SETTING_KEYS)}")
    s.add_argument("key")
    s.add_argument("value")
    s = add("unset-setting", c.cmd_unset_setting, "remove a setting")
    s.add_argument("key")
    s = add("fix-key", c.cmd_fix_key, "move a key VALUE found in a legacy row's api_key_env into the keystore")
    s.add_argument("alias")
    s = add("costs", c.cmd_costs, "cost summary from the billing table")
    s.add_argument("--days", type=int, default=30)
    purge.add_parser(add)
    logmigrate.add_parser(add)
    s = add("doctor", c.cmd_doctor, "check the installation (no network unless --ping, never prints a secret)")
    s.add_argument("--json", action="store_true",
                   help="the model-list report as JSON (keys present, last ping, config problems; for the trays)")
    s.add_argument("--ping", action="store_true",
                   help="with --json: ping every model whose key is present (4 at a time, minimal requests that may "
                        "cost a little; paid models are skipped once the monthly cap is reached) and store the result")
