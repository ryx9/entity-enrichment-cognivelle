"""Safe read-only preview and import from legacy outreach-agent SQLite DB."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .db import get_conn, init_unified_db

DEFAULT_LEGACY_DB = Path("/home/rixx/Projects/Personal/outreach-agent/outreach.db")


def _open_readonly(path: Path) -> sqlite3.Connection:
    if not path.exists():
        raise FileNotFoundError(f"Database file not found: {path}")
    uri = path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    return conn


def preview_legacy_db(db_path: str | Path | None = None) -> dict[str, Any]:
    path = Path(db_path) if db_path else DEFAULT_LEGACY_DB
    if not path.exists():
        return {"exists": False, "path": str(path), "counts": {}}
    conn = _open_readonly(path)
    try:
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        counts: dict[str, int] = {}
        for t in (
            "leads",
            "job_observations",
            "lead_assessments",
            "emails",
            "company_context",
            "suppression",
            "job_source_polls",
            "sheet_inputs",
            "draft_checks",
        ):
            if t in tables:
                counts[t] = conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
        return {"exists": True, "path": str(path), "counts": counts}
    finally:
        conn.close()


def _extract_email_and_link(payload_json: str | None) -> tuple[str, str, str, int]:
    if not payload_json:
        return "", "", "", 0
    try:
        data = json.loads(payload_json)
    except json.JSONDecodeError:
        return "", "", "", 0
    link = str(data.get("source_link") or data.get("canonical_link") or "")
    email = str(data.get("contact_email") or "")
    location = str(data.get("location") or "")
    apply_through = 1 if data.get("apply_through_source") else 0
    return link, email, location, apply_through


def import_legacy_db(db_path: str | Path | None = None) -> dict[str, Any]:
    """Import all rows from legacy outreach-agent DB idempotently."""
    path = Path(db_path) if db_path else DEFAULT_LEGACY_DB
    init_unified_db()
    src = _open_readonly(path)
    imported = {
        "leads": 0,
        "observations": 0,
        "assessments": 0,
        "emails": 0,
        "company_context": 0,
        "suppression": 0,
        "source_polls": 0,
        "startups_triaged": 0,
    }
    try:
        src_tables = {
            r[0]
            for r in src.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        sheet_map: dict[str, dict[str, Any]] = {}
        if "sheet_inputs" in src_tables:
            for r in src.execute("SELECT lead_id, payload_json FROM sheet_inputs"):
                try:
                    sheet_map[r["lead_id"]] = json.loads(r["payload_json"])
                except json.JSONDecodeError:
                    pass

        obs_meta: dict[str, tuple[str, str, str, int]] = {}
        if "job_observations" in src_tables:
            for r in src.execute(
                "SELECT lead_id, canonical_link, payload_json FROM job_observations"
            ):
                link, email, loc, ats = _extract_email_and_link(r["payload_json"])
                obs_meta[r["lead_id"]] = (link or r["canonical_link"] or "", email, loc, ats)

        with get_conn() as dst:
            if "leads" in src_tables:
                rows = src.execute("SELECT * FROM leads").fetchall()
                for r in rows:
                    lid = r["id"]
                    link, email, loc, ats = obs_meta.get(lid, ("", "", "", 0))
                    notes = ""
                    if lid in sheet_map:
                        sm = sheet_map[lid]
                        email = email or str(sm.get("contact_email") or "")
                        link = link or str(sm.get("source_link") or "")
                        notes = str(sm.get("notes") or "")
                    cur = dst.execute(
                        """INSERT OR IGNORE INTO oa_leads
                           (id, domain, company, role, source, hash, status, fit, cv,
                            source_link, contact_email, location, apply_through_source, notes, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            lid,
                            r["domain"] or "",
                            r["company"] or "Unknown",
                            r["role"],
                            r["source"] or "unknown",
                            r["hash"],
                            r["status"] or "New",
                            r["fit"],
                            r["cv"],
                            link or None,
                            email or None,
                            loc or None,
                            ats,
                            notes or None,
                            r["created_at"],
                        ),
                    )
                    imported["leads"] += cur.rowcount

                    if r["source"] in ("show_hn", "yc_launches", "funding_news", "product_hunt"):
                        bucket = "founder_outreach" if r["source"] in ("yc_launches", "funding_news", "product_hunt") else "new_startup"
                        tcur = dst.execute(
                            """INSERT OR IGNORE INTO oa_startup_triage (lead_id, bucket, status, notes)
                               VALUES (?, ?, 'New', '')""",
                            (lid, bucket),
                        )
                        imported["startups_triaged"] += tcur.rowcount

            if "job_observations" in src_tables:
                for r in src.execute("SELECT * FROM job_observations"):
                    cur = dst.execute(
                        """INSERT OR IGNORE INTO oa_job_observations
                           (source, external_id, lead_id, canonical_link, signature, payload_json, first_seen, last_seen, expires_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            r["source"],
                            r["external_id"],
                            r["lead_id"],
                            r["canonical_link"],
                            r["signature"],
                            r["payload_json"],
                            r["first_seen"],
                            r["last_seen"],
                            r["expires_at"],
                        ),
                    )
                    imported["observations"] += cur.rowcount

            if "lead_assessments" in src_tables:
                for r in src.execute("SELECT * FROM lead_assessments"):
                    cur = dst.execute(
                        """INSERT OR IGNORE INTO oa_lead_assessments
                           (lead_id, score_reason, cv_reason, company_text, is_remote, assessed_at)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (
                            r["lead_id"],
                            r["score_reason"],
                            r["cv_reason"],
                            r["company_text"],
                            r["is_remote"],
                            r["assessed_at"],
                        ),
                    )
                    imported["assessments"] += cur.rowcount

            if "emails" in src_tables:
                existing_lead_emails = {
                    (r[0], r[1], r[2])
                    for r in dst.execute("SELECT lead_id, subject, kind FROM oa_emails").fetchall()
                }
                for r in src.execute("SELECT * FROM emails"):
                    key = (r["lead_id"], r["subject"], r["kind"])
                    if key in existing_lead_emails:
                        continue
                    lrow = dst.execute(
                        "SELECT contact_email, cv FROM oa_leads WHERE id = ?",
                        (r["lead_id"],),
                    ).fetchone()
                    recipient = lrow["contact_email"] if lrow else ""
                    cv = lrow["cv"] if lrow else ""
                    cur = dst.execute(
                        """INSERT INTO oa_emails
                           (lead_id, subject, original_body, final_body, kind, status, recipient, cv,
                            gmail_draft_id, approved_at, sent_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            r["lead_id"],
                            r["subject"],
                            r["original_body"],
                            r["final_body"],
                            r["kind"],
                            r["status"],
                            recipient or "",
                            cv or "",
                            r["gmail_draft_id"],
                            r["approved_at"],
                            r["sent_at"],
                        ),
                    )
                    imported["emails"] += cur.rowcount

            if "company_context" in src_tables:
                for r in src.execute("SELECT * FROM company_context"):
                    cur = dst.execute(
                        """INSERT OR IGNORE INTO oa_company_context (domain, text, fetched_at)
                           VALUES (?, ?, ?)""",
                        (r["domain"], r["text"], r["fetched_at"]),
                    )
                    imported["company_context"] += cur.rowcount

            if "suppression" in src_tables:
                for r in src.execute("SELECT * FROM suppression"):
                    cur = dst.execute(
                        """INSERT OR IGNORE INTO oa_suppression (value, reason, added_at)
                           VALUES (?, ?, ?)""",
                        (r["value"], r["reason"], r["added_at"]),
                    )
                    imported["suppression"] += cur.rowcount

            if "job_source_polls" in src_tables:
                for r in src.execute("SELECT * FROM job_source_polls"):
                    cur = dst.execute(
                        """INSERT OR REPLACE INTO oa_job_source_polls (source, last_poll)
                           VALUES (?, ?)""",
                        (r["source"], r["last_poll"]),
                    )
                    imported["source_polls"] += cur.rowcount
    finally:
        src.close()

    return {"source_path": str(path), "imported": imported}
