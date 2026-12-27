"""Unified Outreach & Review Queue (Job Emails + Client Email + WhatsApp + Blacklist)."""

from __future__ import annotations

import urllib.parse
import uuid
from typing import Any

from .db import get_conn, now_iso
from .settings import get_workspace_settings


def _wa_link(phone: str, message: str) -> str:
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    return f"https://wa.me/{digits}?text={urllib.parse.quote(message)}" if digits else ""


def get_unified_queue() -> dict[str, Any]:
    settings = get_workspace_settings()
    with get_conn() as conn:
        job_emails = [
            dict(r)
            for r in conn.execute(
                """SELECT e.*, l.company, l.role, l.domain, l.source, l.source_link, l.fit
                   FROM oa_emails e
                   JOIN oa_leads l ON l.id = e.lead_id
                   ORDER BY e.id DESC
                   LIMIT 200"""
            ).fetchall()
        ]
        client_emails = [
            dict(r)
            for r in conn.execute(
                """SELECT d.*, b.name AS business_name, b.website
                   FROM email_drafts d
                   LEFT JOIN businesses b ON b.id = d.business_id
                   ORDER BY d.created_at DESC
                   LIMIT 200"""
            ).fetchall()
        ]
        wa_drafts = [
            {
                **dict(r),
                "wa_link": _wa_link(r["recipient_phone"], r["message"]),
            }
            for r in conn.execute(
                """SELECT w.*, b.name AS business_name
                   FROM whatsapp_drafts w
                   LEFT JOIN businesses b ON b.id = w.business_id
                   ORDER BY w.created_at DESC
                   LIMIT 200"""
            ).fetchall()
        ]
        suppression = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM oa_suppression ORDER BY added_at DESC"
            ).fetchall()
        ]
        sent_today = conn.execute(
            """SELECT COUNT(*) FROM oa_emails
               WHERE sent_at IS NOT NULL AND date(sent_at) = date('now')"""
        ).fetchone()[0]

    return {
        "job_emails": job_emails,
        "client_emails": client_emails,
        "whatsapp_drafts": wa_drafts,
        "suppression": suppression,
        "daily_cap": int(settings.get("daily_send_cap", 15)),
        "sent_today": sent_today,
    }


def update_job_email(email_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM oa_emails WHERE id = ?", (email_id,)).fetchone()
        if not row:
            raise KeyError("Job email draft not found")
        subject = patch.get("subject", row["subject"])
        final_body = patch.get("body", row["final_body"] or row["original_body"])
        recipient = patch.get("recipient", row["recipient"])
        status = patch.get("status", row["status"])
        approved_at = row["approved_at"]
        sent_at = row["sent_at"]
        if status in ("Approve", "Approved") and not approved_at:
            approved_at = now_iso()
        if status == "Sent" and not sent_at:
            sent_at = now_iso()
        conn.execute(
            """UPDATE oa_emails
               SET subject = ?, final_body = ?, recipient = ?, status = ?, approved_at = ?, sent_at = ?
               WHERE id = ?""",
            (subject, final_body, recipient, status, approved_at, sent_at, email_id),
        )
        if status == "Sent":
            conn.execute("UPDATE oa_leads SET status = 'Sent' WHERE id = ?", (row["lead_id"],))
        elif status == "Rejected":
            conn.execute("UPDATE oa_leads SET status = 'Rejected' WHERE id = ?", (row["lead_id"],))
        updated = dict(conn.execute("SELECT * FROM oa_emails WHERE id = ?", (email_id,)).fetchone())
    return updated


def create_client_email_draft(payload: dict[str, Any]) -> dict[str, Any]:
    recipient = str(payload.get("recipient") or "").strip()
    subject = str(payload.get("subject") or "").strip()
    body = str(payload.get("body") or "").strip()
    if not recipient or not subject or not body:
        raise ValueError("recipient, subject, and body are required")
    draft_id = str(uuid.uuid4())
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO email_drafts (id, business_id, recipient, subject, body, status, created_at)
               VALUES (?, ?, ?, ?, ?, 'pending', ?)""",
            (draft_id, payload.get("business_id"), recipient, subject, body, now_iso()),
        )
        row = dict(conn.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone())
    return row


def update_client_email_draft(draft_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone()
        if not row:
            raise KeyError("Client email draft not found")
        subject = patch.get("subject", row["subject"])
        body = patch.get("body", row["body"])
        status = patch.get("status", row["status"])
        sent_at = now_iso() if status == "sent" and not row["sent_at"] else row["sent_at"]
        conn.execute(
            "UPDATE email_drafts SET subject = ?, body = ?, status = ?, sent_at = ? WHERE id = ?",
            (subject, body, status, sent_at, draft_id),
        )
        return dict(conn.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone())


def create_wa_draft(payload: dict[str, Any]) -> dict[str, Any]:
    phone = str(payload.get("recipient_phone") or "").strip()
    message = str(payload.get("message") or "").strip()
    if not phone or not message:
        raise ValueError("recipient_phone and message are required")
    draft_id = str(uuid.uuid4())
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO whatsapp_drafts (id, business_id, recipient_phone, message, status, created_at)
               VALUES (?, ?, ?, ?, 'pending', ?)""",
            (draft_id, payload.get("business_id"), phone, message, now_iso()),
        )
        row = dict(conn.execute("SELECT * FROM whatsapp_drafts WHERE id = ?", (draft_id,)).fetchone())
    row["wa_link"] = _wa_link(row["recipient_phone"], row["message"])
    return row


def update_wa_draft(draft_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM whatsapp_drafts WHERE id = ?", (draft_id,)).fetchone()
        if not row:
            raise KeyError("WhatsApp draft not found")
        message = patch.get("message", row["message"])
        status = patch.get("status", row["status"])
        sent_at = now_iso() if status == "sent" and not row["sent_at"] else row["sent_at"]
        conn.execute(
            "UPDATE whatsapp_drafts SET message = ?, status = ?, sent_at = ? WHERE id = ?",
            (message, status, sent_at, draft_id),
        )
        updated = dict(conn.execute("SELECT * FROM whatsapp_drafts WHERE id = ?", (draft_id,)).fetchone())
    updated["wa_link"] = _wa_link(updated["recipient_phone"], updated["message"])
    return updated


def add_suppression(value: str, reason: str = "Manual blacklist") -> dict[str, Any]:
    clean = value.strip().lower()
    if not clean:
        raise ValueError("value is required")
    with get_conn() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO oa_suppression (value, reason, added_at)
               VALUES (?, ?, ?)""",
            (clean, reason.strip() or "Manual blacklist", now_iso()),
        )
    return {"value": clean, "reason": reason}


def remove_suppression(value: str) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("DELETE FROM oa_suppression WHERE value = ?", (value.strip().lower(),))
    return {"deleted": value.strip().lower()}
