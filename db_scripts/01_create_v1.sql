PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS mentors (
    code TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

CREATE TABLE IF NOT EXISTS clients (
    code TEXT PRIMARY KEY,
    alias TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    client_code TEXT NOT NULL REFERENCES clients(code),
    mentor_code TEXT NOT NULL REFERENCES mentors(code),
    target_date TEXT NOT NULL,
    primary_start_min INTEGER NOT NULL CHECK (primary_start_min >= 0 AND primary_start_min < 1440),
    primary_end_min INTEGER NOT NULL CHECK (primary_end_min > primary_start_min AND primary_end_min <= 1440),
    backup_start_min INTEGER,
    backup_end_min INTEGER,
    status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN (
        'submitted', 'returned_to_a', 'rejected_by_b',
        'scheduled_in_b', 'sent_to_c', 'decided_by_c', 'confirmed_by_b'
    )),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    session_id INTEGER,
    b_comment TEXT DEFAULT '',
    c_decision_public TEXT DEFAULT '',
    c_decision_internal TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS case_revisions (
    revision_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL REFERENCES cases(case_id),
    version INTEGER NOT NULL,
    actor_profile TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    comment TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(case_id, version)
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ref_code TEXT NOT NULL UNIQUE,
    case_id TEXT REFERENCES cases(case_id),
    mentor_code TEXT NOT NULL REFERENCES mentors(code),
    client_code TEXT NOT NULL REFERENCES clients(code),
    session_date TEXT NOT NULL,
    start_min INTEGER NOT NULL CHECK (start_min >= 0 AND start_min < 1440),
    end_min INTEGER NOT NULL CHECK (end_min >= start_min AND end_min <= 1440),
    status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'completed', 'cancelled')),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_invoices (
    invoice_id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_code TEXT NOT NULL UNIQUE,
    client_code TEXT NOT NULL REFERENCES clients(code),
    mentor_code TEXT NOT NULL REFERENCES mentors(code),
    invoice_date TEXT NOT NULL,
    rule_version TEXT NOT NULL DEFAULT 'V1',
    total_minutes INTEGER NOT NULL CHECK (total_minutes >= 0),
    total_blocks INTEGER NOT NULL CHECK (total_blocks >= 0),
    total_amount_rub INTEGER NOT NULL CHECK (total_amount_rub >= 0),
    status TEXT NOT NULL DEFAULT 'closed' CHECK (status IN ('closed', 'void')),
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(client_code, mentor_code, invoice_date, status)
);

CREATE TABLE IF NOT EXISTS invoice_lines (
    line_id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER NOT NULL REFERENCES daily_invoices(invoice_id),
    session_id INTEGER NOT NULL UNIQUE REFERENCES sessions(session_id),
    minutes INTEGER NOT NULL CHECK (minutes >= 0),
    blocks INTEGER NOT NULL CHECK (blocks >= 0),
    amount_rub INTEGER NOT NULL CHECK (amount_rub >= 0)
);

CREATE TABLE IF NOT EXISTS adjustments (
    adjustment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER NOT NULL REFERENCES daily_invoices(invoice_id),
    session_id INTEGER NOT NULL REFERENCES sessions(session_id),
    reason TEXT NOT NULL,
    old_end_min INTEGER NOT NULL,
    new_end_min INTEGER NOT NULL,
    delta_blocks INTEGER NOT NULL,
    delta_amount_rub INTEGER NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS c_decisions (
    decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL REFERENCES cases(case_id),
    base_version INTEGER NOT NULL,
    confirmed_minutes INTEGER NOT NULL CHECK (confirmed_minutes >= 0),
    confirmed_blocks INTEGER NOT NULL CHECK (confirmed_blocks >= 0),
    public_note TEXT NOT NULL,
    internal_note TEXT DEFAULT '',
    author_profile TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    actor_profile TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    action TEXT NOT NULL,
    old_state TEXT NOT NULL,
    new_state TEXT NOT NULL,
    basis_ref TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS processed_commands (
    command_id TEXT PRIMARY KEY,
    actor_profile TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    request_hash TEXT NOT NULL DEFAULT '',
    status_code INTEGER NOT NULL,
    response_json TEXT NOT NULL,
    error_reason TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

