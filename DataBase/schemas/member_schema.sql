PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS user (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    username TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('admin', 'user')),
    _password TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversion_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    username TEXT,
    case_name TEXT,
    gee_code TEXT NOT NULL,
    engine TEXT,
    llm_model TEXT,
    final_oge_code TEXT,
    match_rate NUMERIC,
    feasibility TEXT,
    raw_result_json TEXT,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_conversion_runs_user_id
    ON conversion_runs(user_id);

CREATE INDEX IF NOT EXISTS idx_conversion_runs_created_at
    ON conversion_runs(created_at);

CREATE TABLE IF NOT EXISTS conversion_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    step_index INTEGER NOT NULL,
    step_description TEXT,
    gee_code_snippet TEXT NOT NULL,
    gee_operators_json TEXT,
    mapping_result_json TEXT,
    semantic_analysis TEXT,
    oge_code TEXT,
    feasibility TEXT,
    missing_apis_json TEXT,
    raw_llm_result_json TEXT,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (run_id) REFERENCES conversion_runs(id) ON DELETE CASCADE,
    UNIQUE (run_id, step_index)
);

CREATE INDEX IF NOT EXISTS idx_conversion_steps_run_id
    ON conversion_steps(run_id);
