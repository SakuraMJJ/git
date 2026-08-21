PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS class_mapping (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gee_class TEXT NOT NULL,
    oge_class TEXT,
    is_valid INTEGER NOT NULL DEFAULT 1 CHECK (is_valid IN (0, 1)),
    remark TEXT,
    UNIQUE (gee_class, oge_class)
);

CREATE TABLE IF NOT EXISTS gee_api_info (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    api_full_name TEXT NOT NULL UNIQUE,
    class_name TEXT NOT NULL,
    method_name TEXT,
    return_type TEXT,
    arg_types TEXT,
    arg_count INTEGER NOT NULL DEFAULT 0,
    description TEXT,
    is_analytical INTEGER NOT NULL DEFAULT 1 CHECK (is_analytical IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS oge_api_info (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    api_name TEXT NOT NULL UNIQUE,
    catalog_id INTEGER,
    catalog_name TEXT,
    input_types TEXT,
    output_type TEXT,
    description TEXT,
    is_custom_model INTEGER NOT NULL DEFAULT 0 CHECK (is_custom_model IN (0, 1)),
    is_deprecated INTEGER NOT NULL DEFAULT 0 CHECK (is_deprecated IN (0, 1)),
    is_general_purpose INTEGER NOT NULL DEFAULT 0 CHECK (is_general_purpose IN (0, 1)),
    raw_definition_json TEXT,
    samplecode TEXT
);

CREATE TABLE IF NOT EXISTS mapping_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gee_api_id INTEGER NOT NULL,
    oge_api_id INTEGER NOT NULL,
    candidate_rank INTEGER NOT NULL,
    match_score REAL,
    score_detail TEXT,
    match_reason TEXT,
    FOREIGN KEY (gee_api_id) REFERENCES gee_api_info (id) ON DELETE CASCADE,
    FOREIGN KEY (oge_api_id) REFERENCES oge_api_info (id) ON DELETE CASCADE,
    UNIQUE (gee_api_id, oge_api_id)
);

CREATE TABLE IF NOT EXISTS operator_mapping (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gee_api_id INTEGER NOT NULL,
    oge_api_id INTEGER,
    mapping_type TEXT NOT NULL CHECK (
        mapping_type IN (
            'one_to_one',
            'one_to_many',
            'many_to_one',
            'native_python',
            'missing'
        )
    ),
    combo_steps TEXT,
    native_python_code TEXT,
    confidence REAL,
    llm_judge_detail TEXT,
    verification_status TEXT NOT NULL DEFAULT 'pending_review' CHECK (
        verification_status IN (
            'pending_review',
            'auto_approved',
            'manually_approved',
            'rejected'
        )
    ),
    review_comment TEXT,
    FOREIGN KEY (gee_api_id) REFERENCES gee_api_info (id) ON DELETE CASCADE,
    FOREIGN KEY (oge_api_id) REFERENCES oge_api_info (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_class_mapping_gee_class
    ON class_mapping (gee_class);

CREATE INDEX IF NOT EXISTS idx_class_mapping_oge_class
    ON class_mapping (oge_class);

CREATE INDEX IF NOT EXISTS idx_gee_api_info_class_name
    ON gee_api_info (class_name);

CREATE INDEX IF NOT EXISTS idx_gee_api_info_is_analytical
    ON gee_api_info (is_analytical);

CREATE INDEX IF NOT EXISTS idx_oge_api_info_catalog_id
    ON oge_api_info (catalog_id);

CREATE INDEX IF NOT EXISTS idx_oge_api_info_output_type
    ON oge_api_info (output_type);

CREATE INDEX IF NOT EXISTS idx_oge_api_info_filter_flags
    ON oge_api_info (is_custom_model, is_deprecated, is_general_purpose);

CREATE INDEX IF NOT EXISTS idx_mapping_candidates_gee_api_id
    ON mapping_candidates (gee_api_id);

CREATE INDEX IF NOT EXISTS idx_mapping_candidates_oge_api_id
    ON mapping_candidates (oge_api_id);

CREATE INDEX IF NOT EXISTS idx_operator_mapping_gee_api_id
    ON operator_mapping (gee_api_id);

CREATE INDEX IF NOT EXISTS idx_operator_mapping_oge_api_id
    ON operator_mapping (oge_api_id);
