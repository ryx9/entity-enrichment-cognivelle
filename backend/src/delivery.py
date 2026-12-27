"""Real SMTP email sending, WhatsApp gateway dispatch, and follow-up generation.

Never fakes a send: if SMTP credentials or the WhatsApp gateway service are
not configured/running, returns a clear, actionable error.
"""

from __future__ import annotations

import mimetypes
import os
import smtplib
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from typing import Any

import httpx
from dotenv import dotenv_values

from .db import MCP_DIR, REPO_DIR, get_conn, now_iso
from .settings import CVS_DIR, get_workspace_settings


def _env_lookup(*keys: str) -> str:
    env_files = [REPO_DIR / ".env", MCP_DIR / ".env", REPO_DIR / "agent" / ".env"]
    merged: dict[str, str] = {}
    for ef in env_files:
        if ef.exists():
            for k, v in dotenv_values(ef).items():
                if v is not None and k not in merged:
                    merged[k] = v
    for k in keys:
        val = (os.getenv(k) or merged.get(k) or "").strip()
        if val:
            return val
    return ""


def get_smtp_config() -> dict[str, Any]:
    host = _env_lookup("SMTP_HOST") or "smtp-relay.brevo.com"
    port_raw = _env_lookup("SMTP_PORT", "PORT") or "587"
    try:
        port = int(port_raw)
    except ValueError:
        port = 587
    user = _env_lookup("SMTP_USERNAME", "BREVO_SMTP_USER")
    password = _env_lookup("SMTP_PASSWORD", "BREVO_SMTP_KEY")
    from_email = _env_lookup("SMTP_FROM_EMAIL", "FROM_EMAIL", "MY_EMAIL")
    from_name = _env_lookup("SMTP_FROM_NAME", "FROM_NAME") or get_workspace_settings().get("operator_name") or "Cognivelle"
    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "from_email": from_email,
        "from_name": from_name,
        "configured": bool(user and password and from_email),
    }


def send_smtp_email(
    *,
    recipient: str,
    subject: str,
    body: str,
    attachment_path: Path | None = None,
) -> dict[str, Any]:
    cfg = get_smtp_config()
    if not cfg["configured"]:
        raise RuntimeError(
            "SMTP is not configured. Set SMTP_HOST, SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD, "
            "and SMTP_FROM_EMAIL in mcp/.env (or .env) to enable live sending."
        )
    if not recipient or "@" not in recipient:
        raise ValueError("A valid recipient email address is required")

    msg = EmailMessage()
    msg["From"] = formataddr((cfg["from_name"], cfg["from_email"]))
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(body)

    if attachment_path and attachment_path.exists():
        ctype, _ = mimetypes.guess_type(str(attachment_path))
        maintype, subtype = (ctype or "application/pdf").split("/", 1)
        msg.add_attachment(
            attachment_path.read_bytes(),
            maintype=maintype,
            subtype=subtype,
            filename=attachment_path.name,
        )

    with smtplib.SMTP(cfg["host"], cfg["port"], timeout=20) as server:
        server.ehlo()
        if cfg["port"] in (587, 2525):
            server.starttls()
            server.ehlo()
        server.login(cfg["user"], cfg["password"])
        server.send_message(msg)
    return {"sent": True, "recipient": recipient, "attached": attachment_path.name if (attachment_path and attachment_path.exists()) else None}


def send_whatsapp_gateway(phone: str, message: str) -> dict[str, Any]:
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    if not digits:
        raise ValueError("A valid phone/WhatsApp number is required")
    base_url = _env_lookup("WHATSAPP_SERVICE_URL") or "http://127.0.0.1:3000"
    endpoint = base_url.rstrip("/") + "/sendMessage"
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(endpoint, json={"number": digits, "phone": digits, "message": message})
            if resp.status_code >= 400:
                raise RuntimeError(f"WhatsApp gateway returned {resp.status_code}: {resp.text[:200]}")
            return {"sent": True, "phone": digits, "gateway": endpoint}
    except httpx.ConnectError as exc:
        raise RuntimeError(
            f"WhatsApp gateway is not running at {endpoint}. Start it from Services & Import, "
            "or use the wa.me link to send manually."
        ) from exc


def _is_suppressed(conn, recipient: str, domain: str = "") -> str | None:
    checks = [recipient.strip().lower()]
    if "@" in recipient:
        checks.append(recipient.split("@", 1)[1].strip().lower())
    if domain:
        checks.append(domain.strip().lower())
    for val in [c for c in checks if c]:
        row = conn.execute("SELECT reason FROM oa_suppression WHERE value = ?", (val,)).fetchone()
        if row:
            return f"{val} ({row['reason']})"
    return None


def send_job_email_live(email_id: int) -> dict[str, Any]:
    settings = get_workspace_settings()
    with get_conn() as conn:
        row = conn.execute(
            """SELECT e.*, l.domain, l.company
               FROM oa_emails e JOIN oa_leads l ON l.id = e.lead_id
               WHERE e.id = ?""",
            (email_id,),
        ).fetchone()
        if not row:
            raise KeyError("Job email draft not found")
        if row["status"] == "Sent":
            return {"sent": True, "already_sent": True}
        recipient = str(row["recipient"] or "").strip()
        suppressed = _is_suppressed(conn, recipient, str(row["domain"] or ""))
        if suppressed:
            raise RuntimeError(f"Blocked by suppression list: {suppressed}")
        sent_today = conn.execute(
            "SELECT COUNT(*) FROM oa_emails WHERE sent_at IS NOT NULL AND date(sent_at) = date('now')"
        ).fetchone()[0]
        cap = int(settings.get("daily_send_cap", 15))
        if sent_today >= cap:
            raise RuntimeError(f"Daily send cap reached ({sent_today}/{cap}).")
        cv_name = str(row["cv"] or "general")
        pdf_path = CVS_DIR / f"{cv_name}.pdf"
        subject = row["subject"]
        body = row["final_body"] or row["original_body"]
        lead_id = row["lead_id"]

    result = send_smtp_email(
        recipient=recipient,
        subject=subject,
        body=body,
        attachment_path=pdf_path if pdf_path.exists() else None,
    )
    ts = now_iso()
    with get_conn() as conn:
        conn.execute(
            "UPDATE oa_emails SET status = 'Sent', approved_at = COALESCE(approved_at, ?), sent_at = ? WHERE id = ?",
            (ts, ts, email_id),
        )
        conn.execute("UPDATE oa_leads SET status = 'Sent' WHERE id = ?", (lead_id,))
    return result


def send_client_email_live(draft_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone()
        if not row:
            raise KeyError("Client email draft not found")
        if row["status"] == "sent":
            return {"sent": True, "already_sent": True}
        recipient = str(row["recipient"] or "").strip()
        suppressed = _is_suppressed(conn, recipient)
        if suppressed:
            raise RuntimeError(f"Blocked by suppression list: {suppressed}")
        business_id = row["business_id"]
        subject = row["subject"]
        body = row["body"]

    result = send_smtp_email(recipient=recipient, subject=subject, body=body)
    ts = now_iso()
    with get_conn() as conn:
        conn.execute("UPDATE email_drafts SET status = 'sent', sent_at = ? WHERE id = ?", (ts, draft_id))
        if business_id:
            conn.execute(
                """UPDATE businesses
                   SET last_contacted_at = ?,
                       updated_at = ?,
                       outreach_status = CASE WHEN outreach_status IN ('New', 'Researching', 'Qualified', 'Drafted') THEN 'Contacted' ELSE outreach_status END
                   WHERE id = ?""",
                (ts, ts, business_id),
            )
    return result


def send_wa_draft_live(draft_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM whatsapp_drafts WHERE id = ?", (draft_id,)).fetchone()
        if not row:
            raise KeyError("WhatsApp draft not found")
        phone = str(row["recipient_phone"] or "").strip()
        message = str(row["message"] or "").strip()
        business_id = row["business_id"]

    result = send_whatsapp_gateway(phone, message)
    ts = now_iso()
    with get_conn() as conn:
        conn.execute("UPDATE whatsapp_drafts SET status = 'sent', sent_at = ? WHERE id = ?", (ts, draft_id))
        if business_id:
            conn.execute(
                "UPDATE businesses SET last_contacted_at = ?, updated_at = ? WHERE id = ?",
                (ts, ts, business_id),
            )
    return result


def queue_job_followup(email_id: int) -> dict[str, Any]:
    settings = get_workspace_settings()
    name = settings.get("operator_name") or "Best regards"
    with get_conn() as conn:
        orig = conn.execute(
            """SELECT e.*, l.company, l.role
               FROM oa_emails e JOIN oa_leads l ON l.id = e.lead_id
               WHERE e.id = ?""",
            (email_id,),
        ).fetchone()
        if not orig:
            raise KeyError("Original email draft not found")
        subject = orig["subject"]
        if not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"
        body = (
            f"Hi {orig['company']} team,\n\n"
            f"Quick follow-up on my earlier note regarding the {orig['role'] or 'opportunity'}. "
            f"Happy to send over a short portfolio walkthrough or answer any questions.\n\n"
            f"Best,\n{name}"
        )
        cur = conn.execute(
            """INSERT INTO oa_emails
               (lead_id, subject, original_body, final_body, kind, status, recipient, cv, created_at)
               VALUES (?, ?, ?, ?, 'followup', 'Pending review', ?, ?, ?)""",
            (orig["lead_id"], subject, body, body, orig["recipient"], orig["cv"], now_iso()),
        )
        return dict(conn.execute("SELECT * FROM oa_emails WHERE id = ?", (cur.lastrowid,)).fetchone())


def send_all_pending_job_emails(limit: int = 15) -> dict[str, Any]:
    """Batch-send all pending/approved job & founder emails via SMTP within daily cap."""
    cfg = get_smtp_config()
    if not cfg["configured"]:
        return {
            "sent": 0,
            "skipped": 0,
            "failed": 0,
            "errors": [
                "SMTP not configured. Add SMTP_USERNAME, SMTP_PASSWORD, SMTP_FROM_EMAIL to .env or mcp/.env."
            ],
        }
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id, recipient FROM oa_emails
               WHERE status IN ('Pending review', 'Approved', 'Local draft')
                 AND recipient IS NOT NULL AND recipient LIKE '%@%'
               ORDER BY id ASC
               LIMIT ?""",
            (max(1, min(50, limit)),),
        ).fetchall()
    sent = 0
    failed = 0
    skipped = 0
    errors: list[str] = []
    for r in rows:
        try:
            send_job_email_live(r["id"])
            sent += 1
        except RuntimeError as exc:
            msg = str(exc)
            if "cap reached" in msg.lower():
                skipped += len(rows) - (sent + failed + skipped)
                errors.append(msg)
                break
            if "suppression" in msg.lower():
                skipped += 1
                continue
            failed += 1
            errors.append(msg[:120])
        except Exception as exc:
            failed += 1
            errors.append(str(exc)[:120])
    return {"sent": sent, "skipped": skipped, "failed": failed, "errors": errors[:5]}


def send_all_pending_client_emails(limit: int = 15) -> dict[str, Any]:
    """Batch-send all pending client emails via SMTP."""
    cfg = get_smtp_config()
    if not cfg["configured"]:
        return {
            "sent": 0,
            "skipped": 0,
            "failed": 0,
            "errors": [
                "SMTP not configured. Add SMTP_USERNAME, SMTP_PASSWORD, SMTP_FROM_EMAIL to .env or mcp/.env."
            ],
        }
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id FROM email_drafts
               WHERE status = 'pending'
                 AND recipient IS NOT NULL AND recipient LIKE '%@%'
               ORDER BY created_at ASC
               LIMIT ?""",
            (max(1, min(50, limit)),),
        ).fetchall()
    sent = 0
    failed = 0
    skipped = 0
    errors: list[str] = []
    for r in rows:
        try:
            send_client_email_live(r["id"])
            sent += 1
        except RuntimeError as exc:
            if "suppression" in str(exc).lower():
                skipped += 1
                continue
            failed += 1
            errors.append(str(exc)[:120])
        except Exception as exc:
            failed += 1
            errors.append(str(exc)[:120])
    return {"sent": sent, "skipped": skipped, "failed": failed, "errors": errors[:5]}
