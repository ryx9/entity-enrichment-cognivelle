"""Unified SQLite database layer.

Single source of truth: ``workspace/.enrichment_contacts.sqlite3`` (or
``COGNIVELLE_DB_PATH`` override for tests).

Coexists peacefully with ``enrichment_mcp.tools.contact_store`` tables by
prefixing all remote-job / outreach-agent tables with ``oa_`` and storing
workspace settings in ``app_settings``.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

from dotenv import dotenv_values

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BACKEND_DIR.parent
MCP_DIR = REPO_DIR / "mcp"


def resolve_workspace_dir() -> Path:
    env_file = MCP_DIR / ".env"
    config = dotenv_values(env_file) if env_file.exists() else {}
    raw = os.getenv("MCP_FILE_WORKSPACE") or config.get("MCP_FILE_WORKSPACE") or "../workspace"
    p = Path(raw)
    resolved = (p if p.is_absolute() else (MCP_DIR / p)).resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def get_db_path() -> Path:
    env_override = os.getenv("COGNIVELLE_DB_PATH") or os.getenv("CENTRAL_DB_PATH")
    if env_override:
        p = Path(env_override).resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        return p
    return resolve_workspace_dir() / ".enrichment_contacts.sqlite3"


UNIFIED_SCHEMA = """
-- Legacy enrichment_mcp / CRM tables (created if missing so API works standalone)
CREATE TABLE IF NOT EXISTS businesses (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    website TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY,
    business_id INTEGER NOT NULL,
    name TEXT,
    title TEXT,
    email TEXT,
    phone TEXT,
    source TEXT,
    confidence TEXT,
    contact_key TEXT,
    FOREIGN KEY(business_id) REFERENCES businesses(id)
);

CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY,
    business_id INTEGER,
    name TEXT NOT NULL,
    role TEXT,
    email TEXT,
    phone TEXT,
    team TEXT,
    source TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(business_id) REFERENCES businesses(id)
);

CREATE TABLE IF NOT EXISTS email_drafts (
    id TEXT PRIMARY KEY,
    business_id INTEGER,
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    sent_at TEXT,
    FOREIGN KEY(business_id) REFERENCES businesses(id)
);

CREATE TABLE IF NOT EXISTS tool_runs (
    id INTEGER PRIMARY KEY,
    tool_name TEXT NOT NULL,
    arguments_json TEXT NOT NULL,
    result_json TEXT,
    status TEXT NOT NULL,
    error TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tool_runs_name_time ON tool_runs(tool_name, created_at DESC);

CREATE TABLE IF NOT EXISTS followups (
    id INTEGER PRIMARY KEY,
    business_id INTEGER NOT NULL,
    contact_id INTEGER,
    channel TEXT NOT NULL DEFAULT 'email',
    status TEXT NOT NULL DEFAULT 'pending',
    notes TEXT,
    scheduled_at TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(business_id) REFERENCES businesses(id),
    FOREIGN KEY(contact_id) REFERENCES contacts(id)
);

CREATE TABLE IF NOT EXISTS whatsapp_drafts (
    id TEXT PRIMARY KEY,
    business_id INTEGER,
    recipient_phone TEXT NOT NULL,
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    sent_at TEXT,
    FOREIGN KEY(business_id) REFERENCES businesses(id)
);

CREATE TABLE IF NOT EXISTS team_members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    contact_number TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'all',
    email TEXT,
    is_active INTEGER DEFAULT 1,
    assigned_count INTEGER DEFAULT 0,
    last_assigned_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS places (
    place_id TEXT PRIMARY KEY,
    name TEXT,
    address TEXT,
    lat REAL,
    lng REAL,
    rating REAL,
    review_count INTEGER,
    website TEXT,
    phone TEXT,
    email TEXT,
    description TEXT,
    categories TEXT,
    primary_type TEXT,
    social_links TEXT,
    scraped_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS leads (
    id TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    source TEXT NOT NULL,
    posted_by TEXT NOT NULL,
    user TEXT NOT NULL,
    group_name TEXT NOT NULL,
    posted_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('discarded', 'duplicate', 'assigned')),
    reason TEXT,
    channel TEXT CHECK (channel IN ('call', 'dm', 'mail')),
    contact_value TEXT,
    assigned_name TEXT,
    assigned_role TEXT,
    assigned_number TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Unified app settings (solo/team mode, job config, search presets)
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Remote Jobs & Startup Outreach tables (replacing Google Sheets completely)
CREATE TABLE IF NOT EXISTS oa_leads (
    id TEXT PRIMARY KEY NOT NULL,
    domain TEXT NOT NULL DEFAULT '',
    company TEXT NOT NULL,
    role TEXT,
    source TEXT NOT NULL,
    hash TEXT,
    status TEXT NOT NULL DEFAULT 'New',
    fit INTEGER CHECK (fit IS NULL OR (fit BETWEEN 0 AND 100)),
    cv TEXT,
    owner_member_id INTEGER,
    source_link TEXT,
    contact_email TEXT,
    location TEXT,
    apply_through_source INTEGER NOT NULL DEFAULT 0,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_oa_leads_status ON oa_leads(status);
CREATE INDEX IF NOT EXISTS idx_oa_leads_source ON oa_leads(source);
CREATE INDEX IF NOT EXISTS idx_oa_leads_fit ON oa_leads(fit DESC);

CREATE TABLE IF NOT EXISTS oa_emails (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id TEXT NOT NULL REFERENCES oa_leads(id) ON DELETE CASCADE,
    subject TEXT NOT NULL,
    original_body TEXT NOT NULL,
    final_body TEXT,
    kind TEXT NOT NULL DEFAULT 'initial',
    status TEXT NOT NULL DEFAULT 'Pending review',
    recipient TEXT,
    cv TEXT,
    gmail_draft_id TEXT,
    approved_at TEXT,
    sent_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_oa_emails_status ON oa_emails(status);
CREATE INDEX IF NOT EXISTS idx_oa_emails_lead ON oa_emails(lead_id);

CREATE TABLE IF NOT EXISTS oa_job_observations (
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    lead_id TEXT NOT NULL REFERENCES oa_leads(id) ON DELETE CASCADE,
    canonical_link TEXT NOT NULL,
    signature TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    first_seen INTEGER NOT NULL,
    last_seen INTEGER NOT NULL,
    expires_at INTEGER,
    PRIMARY KEY (source, external_id)
);
CREATE INDEX IF NOT EXISTS idx_oa_obs_link ON oa_job_observations(canonical_link);
CREATE INDEX IF NOT EXISTS idx_oa_obs_lead ON oa_job_observations(lead_id);

CREATE TABLE IF NOT EXISTS oa_job_source_polls (
    source TEXT PRIMARY KEY NOT NULL,
    last_poll INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS oa_company_context (
    domain TEXT PRIMARY KEY NOT NULL,
    text TEXT NOT NULL,
    fetched_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS oa_lead_assessments (
    lead_id TEXT PRIMARY KEY NOT NULL REFERENCES oa_leads(id) ON DELETE CASCADE,
    score_reason TEXT NOT NULL,
    cv_reason TEXT NOT NULL,
    company_text TEXT NOT NULL DEFAULT '',
    is_remote INTEGER NOT NULL CHECK(is_remote IN (0, 1)) DEFAULT 1,
    assessed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS oa_draft_checks (
    lead_id TEXT PRIMARY KEY NOT NULL REFERENCES oa_leads(id) ON DELETE CASCADE,
    attempts INTEGER NOT NULL DEFAULT 0,
    reason TEXT NOT NULL DEFAULT '',
    checked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS oa_suppression (
    value TEXT PRIMARY KEY NOT NULL,
    reason TEXT NOT NULL,
    added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS oa_startup_triage (
    lead_id TEXT PRIMARY KEY NOT NULL REFERENCES oa_leads(id) ON DELETE CASCADE,
    bucket TEXT NOT NULL DEFAULT 'new_startup',
    status TEXT NOT NULL DEFAULT 'New',
    notes TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS oa_api_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key_id TEXT NOT NULL,
    ts TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tokens INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL
);

-- Saved Social Search results (Reddit & Facebook)
CREATE TABLE IF NOT EXISTS social_posts (
    id TEXT PRIMARY KEY,
    platform TEXT NOT NULL CHECK(platform IN ('reddit', 'facebook')),
    community TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    author TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    matched_keywords TEXT NOT NULL DEFAULT '[]',
    intent_score INTEGER NOT NULL DEFAULT 0,
    intent_label TEXT NOT NULL DEFAULT 'unknown',
    status TEXT NOT NULL DEFAULT 'new',
    routed_to TEXT,
    owner_member_id INTEGER,
    published_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_social_posts_platform ON social_posts(platform, status);

-- End-to-end unified pipeline run telemetry
CREATE TABLE IF NOT EXISTS pipeline_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms INTEGER DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'running',
    summary_json TEXT NOT NULL DEFAULT '{}'
);
"""

# Extra columns added safely to businesses if missing (matching contact_store migrations)
_BUSINESS_EXTRA_COLUMNS = {
    "notes": "TEXT DEFAULT ''",
    "outreach_status": "TEXT DEFAULT 'New'",
    "last_contacted_at": "TEXT",
    "opportunity_score": "INTEGER DEFAULT 0",
    "location": "TEXT DEFAULT ''",
    "source": "TEXT DEFAULT 'manual'",
    "source_url": "TEXT DEFAULT ''",
    "category": "TEXT DEFAULT ''",
    "phone": "TEXT DEFAULT ''",
    "email": "TEXT DEFAULT ''",
    "lead_score": "INTEGER DEFAULT 0",
    "is_populated": "INTEGER DEFAULT 0",
    "assigned_member_id": "INTEGER",
    "assigned_member_name": "TEXT",
    "assigned_at": "TEXT",
    "raw_data": "TEXT DEFAULT ''",
    "deal_value": "INTEGER DEFAULT 0",
    "priority": "TEXT DEFAULT 'P2'",
    "next_action": "TEXT DEFAULT ''",
}

_SOCIAL_EXTRA_COLUMNS = {
    "ai_classified": "INTEGER DEFAULT 0",
    "ai_track": "TEXT DEFAULT ''",
    "ai_reason": "TEXT DEFAULT ''",
    "ai_suggested_pitch": "TEXT DEFAULT ''",
    "classified_by": "TEXT DEFAULT 'heuristic'",
}

_OA_LEAD_EXTRA_COLUMNS = {
    "apply_channel": "TEXT DEFAULT ''",      # 'personal' | 'cognivelle'
    "engagement_type": "TEXT DEFAULT ''",    # 'full_time' | 'part_time' | 'contract' | 'freelance' | 'agency_project' | 'founder_collab'
    "channel_reason": "TEXT DEFAULT ''",
    "classified_by": "TEXT DEFAULT 'heuristic'",
}


_INITIALIZED_PATHS: set[str] = set()


def init_unified_db(path: Path | None = None) -> Path:
    db_file = (path or get_db_path()).resolve()
    db_file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_file)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.executescript(UNIFIED_SCHEMA)
        existing_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(businesses)").fetchall()
        }
        for col, definition in _BUSINESS_EXTRA_COLUMNS.items():
            if col not in existing_cols:
                conn.execute(f"ALTER TABLE businesses ADD COLUMN {col} {definition}")
        existing_social_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(social_posts)").fetchall()
        }
        for col, definition in _SOCIAL_EXTRA_COLUMNS.items():
            if col not in existing_social_cols:
                conn.execute(f"ALTER TABLE social_posts ADD COLUMN {col} {definition}")
        existing_oa_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(oa_leads)").fetchall()
        }
        for col, definition in _OA_LEAD_EXTRA_COLUMNS.items():
            if col not in existing_oa_cols:
                conn.execute(f"ALTER TABLE oa_leads ADD COLUMN {col} {definition}")
        conn.commit()
    finally:
        conn.close()
    _INITIALIZED_PATHS.add(str(db_file))
    return db_file


@contextmanager
def get_conn(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    db_file = (path or get_db_path()).resolve()
    if not db_file.exists() or str(db_file) not in _INITIALIZED_PATHS:
        init_unified_db(db_file)
    conn = sqlite3.connect(db_file, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def get_setting(key: str, default: Any = None) -> Any:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT value_json FROM app_settings WHERE key = ?", (key,)
        ).fetchone()
    if not row:
        return default
    try:
        return json.loads(row["value_json"])
    except json.JSONDecodeError:
        return default


def set_setting(key: str, value: Any) -> Any:
    ts = now_iso()
    payload = json.dumps(value)
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO app_settings (key, value_json, updated_at)
               VALUES (?, ?, ?)
               ON CONFLICT(key) DO UPDATE SET
                 value_json = excluded.value_json,
                 updated_at = excluded.updated_at""",
            (key, payload, ts),
        )
    return value
