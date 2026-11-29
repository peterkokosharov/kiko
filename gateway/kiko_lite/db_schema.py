# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""kiko-lite database schema: the CREATE scripts per schema version and the seeded classes / providers.

Data only (no functions); ``db`` imports every name from here and runs them in ``Database._migrate``.
"""

import re

# (name, keyword found in the lower-cased requested model name, role, sort); keyword order as in kiko-full.
_CLASSES_V2 = (
    ("OPUS", "opus", "manager and evaluator of the work", 10),
    ("SONNET", "sonnet", "craftsman (main implementation work)", 20),
    ("HAIKU", "haiku", "laborer (bulk simple work)", 30),
    ("FABLE", "fable", "external auditor", 40),
)
# Planned and proposed classes (docs/site/en/MODEL-CLASSES.md), added by schema v3. Keywords are chosen so that
# no ordinary model name used today (claude-*, gemini-*, gpt-*, deepseek-*, llama-*, openrouter/*) contains one:
# the risky words (coder, guard, router, ocr, realtime, action) carry a "kiko-" prefix.
_CLASSES_V3 = (
    ("VOICE", "voice", "text-to-speech", 50),
    ("EYES", "eyes", "understands images and screenshots", 60),
    ("EARS", "ears", "speech-to-text", 70),
    ("MEMORY", "memory", "embeddings for search and memory (also called EMBED)", 80),
    ("RERANK", "rerank", "reorders search results by relevance", 90),
    ("GUARD", "kiko-guard", "moderation and safety filter", 100),
    ("CODER", "kiko-coder", "code-specialized model", 110),
    ("ROUTER", "kiko-router",
     "tiny fast model that decides which class or handler a request needs (also called CLASSIFIER)", 120),
    ("TUTOR", "tutor", "cheap long-context reader that digests big documents (also called SCOUT)", 130),
    ("OCR", "kiko-ocr", "text and tables from scans or PDFs (also called DOC)", 140),
    ("PAINTER", "painter", "image generation", 150),
    ("VIDEO", "video", "video generation or understanding", 160),
    ("MUSIC", "music", "music and audio generation", 170),
    ("WATCH", "watch",
     "object detection on camera streams, including plates and faces (also called DETECT)", 180),
    ("SENSOR", "sensor", "models over sensor or time-series data, e.g. anomaly detection", 190),
    ("REALTIME", "kiko-realtime", "low-latency voice or chat sessions, streaming both ways", 200),
    ("ACTION", "kiko-action", "computer-use or tool-acting models", 210),
)
# v13: the reviewer class (free providers, reached explicitly by alias, full id or kiko-reviewer)
_CLASSES_V13 = (("REVIEWER", "kiko-reviewer", "reviewer of the work (free providers, used explicitly)", 220),)
DEFAULT_CLASSES = _CLASSES_V2 + _CLASSES_V3 + _CLASSES_V13
CLASSES = tuple(c[0] for c in DEFAULT_CLASSES)  # the seeded names; the model_classes table is the truth
CLASS_NAME = re.compile(r"[A-Z][A-Z0-9_]{0,31}\Z")
# (name, default api_base, conventional key NAME, sort): the providers kiko_lite.providers supports, with the
# base URLs it already uses (schema v4; gemini: the OpenAI-compatible base since v12). A provider the owner deleted
# later is not re-added.
_PROVIDERS_V4 = (
    ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", 10),
    ("nvidia", "https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY", 20),
    ("openai", "https://api.openai.com/v1", "OPENAI_API_KEY", 30),
    ("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", 40),
    ("dashscope", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "DASHSCOPE_API_KEY", 50),
    ("mistral", "https://api.mistral.ai/v1", "MISTRAL_API_KEY", 60),
)
DEFAULT_PROVIDERS = _PROVIDERS_V4
PROVIDER_NAME = re.compile(r"[a-z][a-z0-9_-]{0,31}\Z")

# Copied from kiko-full litellm/proxy/integrations/kiko_sqlite_logger.py (_SCHEMA); keep identical.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS billing (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    model      TEXT    NOT NULL,
    tokens_in  INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    cost_usd   REAL    NOT NULL DEFAULT 0.0,
    ts         TEXT    NOT NULL,
    route      TEXT
);
CREATE TABLE IF NOT EXISTS models (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    alias       TEXT UNIQUE NOT NULL,
    provider    TEXT NOT NULL,
    api_base    TEXT,
    api_key_env TEXT NOT NULL,
    enabled     INTEGER NOT NULL DEFAULT 1,
    status      TEXT NOT NULL DEFAULT 'unknown',
    last_check  TEXT,
    model_class TEXT NOT NULL DEFAULT 'SONNET',
    priority    INTEGER NOT NULL DEFAULT 100
);
CREATE TABLE IF NOT EXISTS responses (
    id          TEXT PRIMARY KEY,
    input_json  TEXT NOT NULL,
    output_json TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

# (table, column, definition) added when missing; the first three are kiko-full's own old ad-hoc migrations.
_COLUMNS = (
    ("billing", "route", "TEXT"),
    ("models", "model_class", "TEXT NOT NULL DEFAULT 'SONNET'"),
    ("models", "priority", "INTEGER NOT NULL DEFAULT 100"),
    ("models", "price_in_per_mtok", "REAL"),
    ("models", "price_out_per_mtok", "REAL"),
    ("models", "price_cache_read_per_mtok", "REAL"),
    ("models", "thinking", "TEXT"),
    ("models", "timeout", "REAL"),
    ("models", "toolshim", "TEXT"),
    ("models", "context_window", "INTEGER"),
    ("models", "max_output", "INTEGER"),
    ("models", "display_name", "TEXT"),
    ("models", "key_ref", "TEXT"),
    ("models", "last_ping_at", "TEXT"),
    ("models", "last_ping_ok", "INTEGER"),
    ("models", "last_ping_ms", "INTEGER"),
    ("models", "last_ping_error", "TEXT"),
    ("models", "backend", "TEXT"),
    ("models", "upstream_model", "TEXT"),
    ("models", "confidential_ok", "INTEGER"),
    ("billing", "attempts", "INTEGER"),
    ("billing", "latency_ms", "INTEGER"),
    ("billing", "upstream_model", "TEXT"),
    ("billing", "error", "TEXT"),
    ("billing", "request_id", "TEXT"),
)

_V1 = """
CREATE TABLE IF NOT EXISTS aliases (glob TEXT PRIMARY KEY, target TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS billing_ts ON billing(ts);
"""

_V2 = """
CREATE TABLE IF NOT EXISTS model_classes (
    name    TEXT PRIMARY KEY,
    keyword TEXT NOT NULL UNIQUE,
    role    TEXT NOT NULL DEFAULT '',
    sort    INTEGER NOT NULL DEFAULT 100
);
"""

_V5 = """
CREATE INDEX IF NOT EXISTS billing_request_id ON billing(request_id);
CREATE INDEX IF NOT EXISTS responses_created_at ON responses(created_at);
"""

_V10 = """
CREATE TABLE IF NOT EXISTS model_roles (
    model_id   INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE,
    class_name TEXT    NOT NULL REFERENCES model_classes(name),
    PRIMARY KEY (model_id, class_name)
);
"""

# Keep model_roles in step when something else (kiko-full, a SQL client) changes models.model_class or deletes a
# model. CREATE ... IF NOT EXISTS: also applied to a database that is already at v10 (see _migrate).
_V10_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS models_role_follow_class AFTER UPDATE OF model_class ON models
WHEN OLD.model_class IS NOT NEW.model_class
BEGIN
    DELETE FROM model_roles WHERE model_id = OLD.id AND class_name = OLD.model_class;
    INSERT OR IGNORE INTO model_roles(model_id, class_name)
        SELECT NEW.id, NEW.model_class WHERE EXISTS (SELECT 1 FROM model_classes WHERE name = NEW.model_class);
END;
CREATE TRIGGER IF NOT EXISTS models_roles_cleanup AFTER DELETE ON models
BEGIN
    DELETE FROM model_roles WHERE model_id = OLD.id;
END;
"""
_V10_TRIGGER_NAMES = {"models_role_follow_class", "models_roles_cleanup"}

_V13 = """
CREATE TABLE IF NOT EXISTS backends (
    name            TEXT PRIMARY KEY,
    kind            TEXT NOT NULL,
    provider_type   TEXT,
    base_url        TEXT,
    quirks          TEXT,
    managed         INTEGER NOT NULL DEFAULT 0,
    launcher        TEXT,
    port            INTEGER,
    config_dir      TEXT,
    autostart       INTEGER NOT NULL DEFAULT 0,
    auth            TEXT NOT NULL DEFAULT 'key_ref',
    key_ref         TEXT,
    allow_env_keys  INTEGER NOT NULL DEFAULT 0,
    confidential_ok INTEGER NOT NULL DEFAULT 1,
    vendor          TEXT,
    profile         TEXT,
    enabled         INTEGER NOT NULL DEFAULT 1,
    sort            INTEGER NOT NULL DEFAULT 100,
    note            TEXT,
    status          TEXT,
    status_at       TEXT,
    status_error    TEXT,
    status_ms       INTEGER
);
"""

_V4 = """
CREATE TABLE IF NOT EXISTS providers (
    name        TEXT PRIMARY KEY,
    api_base    TEXT NOT NULL,
    api_key_env TEXT NOT NULL,
    sort        INTEGER NOT NULL DEFAULT 100
);
"""
