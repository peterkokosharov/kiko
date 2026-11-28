-- kiko.db written by kiko-lite schema v12 (git 057875a), dumped with sqlite3 iterdump
-- PRAGMA user_version=12
BEGIN TRANSACTION;
CREATE TABLE aliases (glob TEXT PRIMARY KEY, target TEXT NOT NULL);
INSERT INTO "aliases" VALUES('claude-3-*','sonnet');
CREATE TABLE billing (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    model      TEXT    NOT NULL,
    tokens_in  INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    cost_usd   REAL    NOT NULL DEFAULT 0.0,
    ts         TEXT    NOT NULL,
    route      TEXT
, attempts INTEGER, latency_ms INTEGER, upstream_model TEXT, error TEXT, request_id TEXT);
CREATE TABLE model_classes (
    name    TEXT PRIMARY KEY,
    keyword TEXT NOT NULL UNIQUE,
    role    TEXT NOT NULL DEFAULT '',
    sort    INTEGER NOT NULL DEFAULT 100
);
INSERT INTO "model_classes" VALUES('OPUS','opus','manager and evaluator of the work',10);
INSERT INTO "model_classes" VALUES('SONNET','sonnet','craftsman (main implementation work)',20);
INSERT INTO "model_classes" VALUES('HAIKU','haiku','laborer (bulk simple work)',30);
INSERT INTO "model_classes" VALUES('FABLE','fable','external auditor',40);
INSERT INTO "model_classes" VALUES('VOICE','voice','text-to-speech',50);
INSERT INTO "model_classes" VALUES('EYES','eyes','understands images and screenshots',60);
INSERT INTO "model_classes" VALUES('EARS','ears','speech-to-text',70);
INSERT INTO "model_classes" VALUES('MEMORY','memory','embeddings for search and memory (also called EMBED)',80);
INSERT INTO "model_classes" VALUES('RERANK','rerank','reorders search results by relevance',90);
INSERT INTO "model_classes" VALUES('GUARD','kiko-guard','moderation and safety filter',100);
INSERT INTO "model_classes" VALUES('CODER','kiko-coder','code-specialized model',110);
INSERT INTO "model_classes" VALUES('ROUTER','kiko-router','tiny fast model that decides which class or handler a request needs (also called CLASSIFIER)',120);
INSERT INTO "model_classes" VALUES('TUTOR','tutor','cheap long-context reader that digests big documents (also called SCOUT)',130);
INSERT INTO "model_classes" VALUES('OCR','kiko-ocr','text and tables from scans or PDFs (also called DOC)',140);
INSERT INTO "model_classes" VALUES('PAINTER','painter','image generation',150);
INSERT INTO "model_classes" VALUES('VIDEO','video','video generation or understanding',160);
INSERT INTO "model_classes" VALUES('MUSIC','music','music and audio generation',170);
INSERT INTO "model_classes" VALUES('WATCH','watch','object detection on camera streams, including plates and faces (also called DETECT)',180);
INSERT INTO "model_classes" VALUES('SENSOR','sensor','models over sensor or time-series data, e.g. anomaly detection',190);
INSERT INTO "model_classes" VALUES('REALTIME','kiko-realtime','low-latency voice or chat sessions, streaming both ways',200);
INSERT INTO "model_classes" VALUES('ACTION','kiko-action','computer-use or tool-acting models',210);
CREATE TABLE model_roles (
    model_id   INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE,
    class_name TEXT    NOT NULL REFERENCES model_classes(name),
    PRIMARY KEY (model_id, class_name)
);
INSERT INTO "model_roles" VALUES(1,'HAIKU');
INSERT INTO "model_roles" VALUES(2,'SONNET');
INSERT INTO "model_roles" VALUES(3,'OPUS');
INSERT INTO "model_roles" VALUES(4,'OPUS');
INSERT INTO "model_roles" VALUES(5,'HAIKU');
INSERT INTO "model_roles" VALUES(6,'SONNET');
INSERT INTO "model_roles" VALUES(7,'SONNET');
INSERT INTO "model_roles" VALUES(8,'SONNET');
INSERT INTO "model_roles" VALUES(9,'FABLE');
INSERT INTO "model_roles" VALUES(10,'SONNET');
INSERT INTO "model_roles" VALUES(11,'SONNET');
CREATE TABLE models (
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
, price_in_per_mtok REAL, price_out_per_mtok REAL, price_cache_read_per_mtok REAL, thinking TEXT, timeout REAL, toolshim TEXT, context_window INTEGER, max_output INTEGER, display_name TEXT, key_ref TEXT, last_ping_at TEXT, last_ping_ok INTEGER, last_ping_ms INTEGER, last_ping_error TEXT);
INSERT INTO "models" VALUES(1,'haiku','cgw/haiku','http://127.0.0.1:4100/v1','CGW_TOKEN',1,'unknown',NULL,'HAIKU',100,0.0,0.0,0.0,NULL,NULL,NULL,NULL,NULL,NULL,'CGW_TOKEN',NULL,NULL,NULL,NULL);
INSERT INTO "models" VALUES(2,'sonnet','cgw/sonnet','http://127.0.0.1:4100/v1','CGW_TOKEN',1,'unknown',NULL,'SONNET',100,0.0,0.0,0.0,NULL,NULL,NULL,NULL,NULL,NULL,'CGW_TOKEN',NULL,NULL,NULL,NULL);
INSERT INTO "models" VALUES(3,'opus','cgw/opus','http://127.0.0.1:4100/v1','CGW_TOKEN',1,'unknown',NULL,'OPUS',100,0.0,0.0,0.0,NULL,NULL,NULL,NULL,NULL,NULL,'CGW_TOKEN',NULL,NULL,NULL,NULL);
INSERT INTO "models" VALUES(4,'nemotron-ultra','nvidia/nvidia/nemotron-3-ultra-55b',NULL,'NVIDIA_API_KEY',1,'unknown',NULL,'OPUS',50,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'NVIDIA_API_KEY',NULL,NULL,NULL,NULL);
INSERT INTO "models" VALUES(5,'flash','google/gemini-3.8-flash',NULL,'GEMINI_API_KEY',1,'unknown',NULL,'HAIKU',60,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'GEMINI_API_KEY',NULL,NULL,NULL,NULL);
INSERT INTO "models" VALUES(6,'kimi','groq/moonshotai/kimi-k2',NULL,'GROQ_API_KEY',1,'unknown',NULL,'SONNET',70,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'GROQ_API_KEY',NULL,NULL,NULL,NULL);
INSERT INTO "models" VALUES(7,'mistral-large','mistral/mistral-large-latest',NULL,'MISTRAL_API_KEY',1,'unknown',NULL,'SONNET',80,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'MISTRAL_API_KEY',NULL,NULL,NULL,NULL);
INSERT INTO "models" VALUES(8,'acme-m1','acme/m1','https://llm.acme.example/v1','ACME_API_KEY',1,'unknown',NULL,'SONNET',90,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'ACME_API_KEY',NULL,NULL,NULL,NULL);
INSERT INTO "models" VALUES(9,'other','weird/model-x','https://other.example.org/v1','OTHER_API_KEY',1,'unknown',NULL,'FABLE',90,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'OTHER_API_KEY',NULL,NULL,NULL,NULL);
INSERT INTO "models" VALUES(10,'gpt','gpt-4o',NULL,'OPENAI_API_KEY',1,'unknown',NULL,'SONNET',95,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'OPENAI_API_KEY',NULL,NULL,NULL,NULL);
INSERT INTO "models" VALUES(11,'broken','anthropic/claude-x',NULL,'ANTHROPIC_API_KEY',1,'unknown',NULL,'SONNET',99,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'ANTHROPIC_API_KEY',NULL,NULL,NULL,NULL);
CREATE TABLE providers (
    name        TEXT PRIMARY KEY,
    api_base    TEXT NOT NULL,
    api_key_env TEXT NOT NULL,
    sort        INTEGER NOT NULL DEFAULT 100
);
INSERT INTO "providers" VALUES('gemini','https://generativelanguage.googleapis.com/v1beta/openai','GEMINI_API_KEY',10);
INSERT INTO "providers" VALUES('nvidia','https://integrate.api.nvidia.com/v1','NVIDIA_API_KEY',20);
INSERT INTO "providers" VALUES('openai','https://api.openai.com/v1','OPENAI_API_KEY',30);
INSERT INTO "providers" VALUES('groq','https://api.groq.com/openai/v1','GROQ_API_KEY',40);
INSERT INTO "providers" VALUES('dashscope','https://dashscope-intl.aliyuncs.com/compatible-mode/v1','DASHSCOPE_API_KEY',50);
INSERT INTO "providers" VALUES('mistral','https://api.mistral.ai/v1','MISTRAL_API_KEY',60);
INSERT INTO "providers" VALUES('cgw','http://127.0.0.1:4100/v1','CGW_TOKEN',70);
INSERT INTO "providers" VALUES('acme','https://llm.acme.example/v1','ACME_API_KEY',80);
CREATE TABLE responses (
    id          TEXT PRIMARY KEY,
    input_json  TEXT NOT NULL,
    output_json TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT INTO "settings" VALUES('monthly_cap_usd','20');
CREATE INDEX billing_ts ON billing(ts);
CREATE INDEX billing_request_id ON billing(request_id);
CREATE INDEX responses_created_at ON responses(created_at);
CREATE TRIGGER models_role_follow_class AFTER UPDATE OF model_class ON models
WHEN OLD.model_class IS NOT NEW.model_class
BEGIN
    DELETE FROM model_roles WHERE model_id = OLD.id AND class_name = OLD.model_class;
    INSERT OR IGNORE INTO model_roles(model_id, class_name)
        SELECT NEW.id, NEW.model_class WHERE EXISTS (SELECT 1 FROM model_classes WHERE name = NEW.model_class);
END;
CREATE TRIGGER models_roles_cleanup AFTER DELETE ON models
BEGIN
    DELETE FROM model_roles WHERE model_id = OLD.id;
END;
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('models',11);
COMMIT;
