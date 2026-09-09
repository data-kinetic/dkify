-- dkify local store v1
-- Applied by dkify.store.db.migrate(). Do not ship a populated .db.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    parent_run_id TEXT,
    command TEXT NOT NULL DEFAULT '',
    kind TEXT,
    agent TEXT,
    model_alias TEXT,
    model_id TEXT,
    feature TEXT,
    task_id TEXT,
    outcome TEXT NOT NULL DEFAULT 'no_result',
    error TEXT,
    commit_sha TEXT,
    started_at TEXT,
    ended_at TEXT,
    source TEXT NOT NULL DEFAULT 'ledger',
    payload TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_runs_feature_task ON runs (feature, task_id);
CREATE INDEX IF NOT EXISTS idx_runs_outcome ON runs (outcome);
CREATE INDEX IF NOT EXISTS idx_runs_ended ON runs (ended_at);

CREATE TABLE IF NOT EXISTS gates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    name TEXT NOT NULL,
    command TEXT,
    exit_code INTEGER,
    elapsed_ms INTEGER,
    passed INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (run_id) REFERENCES runs(run_id)
);

CREATE INDEX IF NOT EXISTS idx_gates_run ON gates (run_id);

CREATE TABLE IF NOT EXISTS work_items (
    feature TEXT NOT NULL,
    task_id TEXT NOT NULL,
    stage TEXT,
    tick INTEGER NOT NULL DEFAULT 0,
    last_outcome TEXT,
    last_run_id TEXT,
    last_error TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (feature, task_id)
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    kind TEXT NOT NULL,
    feature TEXT,
    task_id TEXT,
    detail TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_kind ON events (kind);

CREATE TABLE IF NOT EXISTS mesh_projects (
    name TEXT NOT NULL,
    tag TEXT NOT NULL,
    repo_remote TEXT,
    repo_path TEXT,
    agents TEXT NOT NULL DEFAULT '[]',
    enrolled_at TEXT NOT NULL,
    last_seen_at TEXT,
    PRIMARY KEY (name, tag)
);

CREATE TABLE IF NOT EXISTS mesh_status (
    project TEXT NOT NULL,
    tag TEXT NOT NULL,
    branch TEXT,
    active_spec TEXT,
    stage TEXT,
    blocking_on TEXT NOT NULL DEFAULT '[]',
    blocked_by_us TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (project, tag)
);

CREATE TABLE IF NOT EXISTS mesh_handoffs (
    id TEXT NOT NULL,
    tag TEXT NOT NULL,
    frm TEXT NOT NULL,
    "to" TEXT NOT NULL,
    topic TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'open',
    opened_at TEXT NOT NULL,
    opened_by TEXT NOT NULL DEFAULT '',
    closed_at TEXT,
    closed_by TEXT,
    close_reason TEXT,
    revision INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (id, tag)
);

CREATE TABLE IF NOT EXISTS mesh_handoff_responses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    handoff_id TEXT NOT NULL,
    tag TEXT NOT NULL,
    at TEXT NOT NULL,
    author TEXT NOT NULL,
    message TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_mesh_responses ON mesh_handoff_responses (handoff_id, tag);

CREATE TABLE IF NOT EXISTS mesh_decisions (
    slug TEXT NOT NULL,
    tag TEXT NOT NULL,
    title TEXT NOT NULL,
    decided_on TEXT NOT NULL,
    projects TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'accepted',
    body TEXT NOT NULL DEFAULT '',
    superseded_by TEXT,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (slug, tag)
);

CREATE TABLE IF NOT EXISTS model_catalog (
    provider TEXT NOT NULL,
    model_id TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    PRIMARY KEY (provider, model_id)
);

CREATE TABLE IF NOT EXISTS model_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    review_id INTEGER,
    case_id TEXT NOT NULL,
    alias TEXT NOT NULL,
    provider_id TEXT,
    outcome TEXT NOT NULL,
    latency_s REAL,
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    thinking_tokens INTEGER DEFAULT 0,
    cost_usd REAL,
    reviewed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_model_scores_alias ON model_scores (alias);

CREATE TABLE IF NOT EXISTS model_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    new_ids TEXT NOT NULL DEFAULT '[]',
    skipped TEXT NOT NULL DEFAULT '[]',
    budget_usd REAL,
    dry_run INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS dispatch_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    feature TEXT NOT NULL,
    created_at TEXT NOT NULL,
    planner_alias TEXT,
    source TEXT NOT NULL DEFAULT 'allocate',
    payload TEXT NOT NULL
);
