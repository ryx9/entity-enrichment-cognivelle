"""Client CRM, contacts, followups, and Solo/Team member management."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .db import get_conn, now_iso
from .settings import get_workspace_settings

CRM_STAGES = [
    "New",
    "Researching",
    "Qualified",
    "Drafted",
    "Contacted",
    "Replied",
    "Won",
    "Lost",
]


def list_businesses(
    *,
    search: str = "",
    stage: str = "",
    source: str = "",
    assigned_member_id: int | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if search:
        like = f"%{search}%"
        clauses.append("(b.name LIKE ? OR b.website LIKE ? OR b.location LIKE ? OR b.email LIKE ? OR b.category LIKE ?)")
        params.extend([like, like, like, like, like])
    if stage:
        clauses.append("COALESCE(b.outreach_status, 'New') = ?")
        params.append(stage)
    if source:
        clauses.append("COALESCE(b.source, 'manual') = ?")
        params.append(source)
    if assigned_member_id is not None:
        clauses.append("b.assigned_member_id = ?")
        params.append(assigned_member_id)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn:
        rows = conn.execute(
            f"""SELECT b.*,
                       (SELECT COUNT(*) FROM contacts c WHERE c.business_id = b.id) AS contact_count,
                       (SELECT COUNT(*) FROM followups f WHERE f.business_id = b.id AND f.status = 'pending') AS pending_followups
                FROM businesses b
                {where}
                ORDER BY COALESCE(b.lead_score, b.opportunity_score, 0) DESC, b.updated_at DESC
                LIMIT ?""",
            [*params, limit],
        ).fetchall()
        stage_rows = conn.execute(
            "SELECT COALESCE(outreach_status, 'New') AS stage, COUNT(*) AS cnt FROM businesses GROUP BY stage"
        ).fetchall()

    return {
        "items": [dict(r) for r in rows],
        "stages": {r["stage"]: r["cnt"] for r in stage_rows},
        "stage_order": CRM_STAGES,
    }


def get_business(business_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM businesses WHERE id = ?", (business_id,)).fetchone()
        if not row:
            raise KeyError("Business not found")
        contacts = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM contacts WHERE business_id = ? ORDER BY id DESC", (business_id,)
            ).fetchall()
        ]
        followups = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM followups WHERE business_id = ? ORDER BY created_at DESC", (business_id,)
            ).fetchall()
        ]
        email_drafts = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM email_drafts WHERE business_id = ? ORDER BY created_at DESC", (business_id,)
            ).fetchall()
        ]
        wa_drafts = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM whatsapp_drafts WHERE business_id = ? ORDER BY created_at DESC", (business_id,)
            ).fetchall()
        ]
    return {
        **dict(row),
        "contacts": contacts,
        "followups": followups,
        "email_drafts": email_drafts,
        "whatsapp_drafts": wa_drafts,
    }


def _pick_round_robin_member(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute(
        """SELECT * FROM team_members
           WHERE is_active = 1
           ORDER BY COALESCE(assigned_count, 0) ASC, COALESCE(last_assigned_at, '') ASC, id ASC
           LIMIT 1"""
    ).fetchone()
    return dict(row) if row else None


def create_business(payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("name is required")
    settings = get_workspace_settings()
    ts = now_iso()
    website = str(payload.get("website") or "").strip() or None
    location = str(payload.get("location") or "").strip()
    source = str(payload.get("source") or "manual").strip()
    source_url = str(payload.get("source_url") or "").strip()
    category = str(payload.get("category") or "").strip()
    phone = str(payload.get("phone") or "").strip()
    email = str(payload.get("email") or "").strip()
    notes = str(payload.get("notes") or "").strip()
    status = str(payload.get("outreach_status") or "New").strip()
    score = int(payload.get("lead_score") or payload.get("opportunity_score") or 0)
    deal_value = int(payload.get("deal_value") or 0)
    priority = str(payload.get("priority") or "P2").upper()
    if priority not in ("P1", "P2", "P3"):
        priority = "P2"
    next_action = str(payload.get("next_action") or "").strip()
    assigned_member_id = payload.get("assigned_member_id")
    assigned_member_name = payload.get("assigned_member_name")

    with get_conn() as conn:
        existing = conn.execute("SELECT id FROM businesses WHERE name = ?", (name,)).fetchone()
        if existing:
            return get_business(existing["id"])

        if (
            not assigned_member_id
            and settings.get("workspace_mode") == "team"
            and settings.get("auto_assign_team", True)
        ):
            rr = _pick_round_robin_member(conn)
            if rr:
                assigned_member_id = rr["id"]
                assigned_member_name = rr["name"]
                conn.execute(
                    "UPDATE team_members SET assigned_count = COALESCE(assigned_count, 0) + 1, last_assigned_at = ? WHERE id = ?",
                    (ts, rr["id"]),
                )

        cur = conn.execute(
            """INSERT INTO businesses
               (name, website, updated_at, notes, outreach_status, opportunity_score, lead_score,
                location, source, source_url, category, phone, email, assigned_member_id,
                assigned_member_name, assigned_at, deal_value, priority, next_action)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                name,
                website,
                ts,
                notes,
                status,
                score,
                score,
                location,
                source,
                source_url,
                category,
                phone,
                email,
                assigned_member_id,
                assigned_member_name,
                ts if assigned_member_id else None,
                deal_value,
                priority,
                next_action,
            ),
        )
        biz_id = cur.lastrowid
    return get_business(biz_id)


def update_business(business_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "name",
        "website",
        "notes",
        "outreach_status",
        "opportunity_score",
        "lead_score",
        "location",
        "source",
        "source_url",
        "category",
        "phone",
        "email",
        "is_populated",
        "assigned_member_id",
        "assigned_member_name",
        "deal_value",
        "priority",
        "next_action",
    }
    updates: list[str] = ["updated_at = ?"]
    params: list[Any] = [now_iso()]
    with get_conn() as conn:
        for k, v in patch.items():
            if k in allowed:
                updates.append(f"{k} = ?")
                params.append(v)
        if "assigned_member_id" in patch and patch["assigned_member_id"] and "assigned_member_name" not in patch:
            m = conn.execute("SELECT name FROM team_members WHERE id = ?", (patch["assigned_member_id"],)).fetchone()
            if m:
                updates.append("assigned_member_name = ?")
                params.append(m["name"])
                updates.append("assigned_at = ?")
                params.append(now_iso())
        params.append(business_id)
        conn.execute(f"UPDATE businesses SET {', '.join(updates)} WHERE id = ?", params)
    return get_business(business_id)


def remove_business(business_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("DELETE FROM contacts WHERE business_id = ?", (business_id,))
        conn.execute("DELETE FROM followups WHERE business_id = ?", (business_id,))
        conn.execute("DELETE FROM email_drafts WHERE business_id = ?", (business_id,))
        conn.execute("DELETE FROM whatsapp_drafts WHERE business_id = ?", (business_id,))
        conn.execute("DELETE FROM employees WHERE business_id = ?", (business_id,))
        conn.execute("DELETE FROM businesses WHERE id = ?", (business_id,))
    return {"deleted": business_id}


def add_contact(business_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO contacts (business_id, name, title, email, phone, source, confidence)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                business_id,
                str(payload.get("name") or "").strip(),
                str(payload.get("title") or "").strip(),
                str(payload.get("email") or "").strip(),
                str(payload.get("phone") or "").strip(),
                str(payload.get("source") or "manual").strip(),
                str(payload.get("confidence") or "high").strip(),
            ),
        )
        return dict(conn.execute("SELECT * FROM contacts WHERE id = ?", (cur.lastrowid,)).fetchone())


def remove_contact(contact_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
    return {"deleted": contact_id}


def add_followup(business_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO followups (business_id, contact_id, channel, status, notes, scheduled_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                business_id,
                payload.get("contact_id"),
                str(payload.get("channel") or "email"),
                str(payload.get("status") or "pending"),
                str(payload.get("notes") or ""),
                payload.get("scheduled_at"),
                now_iso(),
            ),
        )
        return dict(conn.execute("SELECT * FROM followups WHERE id = ?", (cur.lastrowid,)).fetchone())


def list_all_followups(status: str = "") -> list[dict[str, Any]]:
    where = "WHERE f.status = ?" if status else ""
    params = (status,) if status else ()
    with get_conn() as conn:
        rows = conn.execute(
            f"""SELECT f.*, b.name AS business_name, b.email AS business_email, b.phone AS business_phone
                FROM followups f
                LEFT JOIN businesses b ON b.id = f.business_id
                {where}
                ORDER BY (f.status = 'pending') DESC, COALESCE(f.scheduled_at, f.created_at) ASC
                LIMIT 200""",
            params,
        ).fetchall()
    return [dict(r) for r in rows]


def update_followup(followup_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM followups WHERE id = ?", (followup_id,)).fetchone()
        if not row:
            raise KeyError("Follow-up not found")
        status = patch.get("status", row["status"])
        notes = patch.get("notes", row["notes"])
        scheduled_at = patch.get("scheduled_at", row["scheduled_at"])
        completed_at = now_iso() if status == "completed" and not row["completed_at"] else row["completed_at"]
        conn.execute(
            "UPDATE followups SET status = ?, notes = ?, scheduled_at = ?, completed_at = ? WHERE id = ?",
            (status, notes, scheduled_at, completed_at, followup_id),
        )
        return dict(conn.execute("SELECT * FROM followups WHERE id = ?", (followup_id,)).fetchone())


def delete_followup(followup_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("DELETE FROM followups WHERE id = ?", (followup_id,))
    return {"deleted": followup_id}


def list_team_members() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT t.*,
                      (SELECT COUNT(*) FROM businesses b WHERE b.assigned_member_id = t.id) AS active_clients,
                      (SELECT COUNT(*) FROM oa_leads o WHERE o.owner_member_id = t.id) AS active_jobs
               FROM team_members t
               ORDER BY t.is_active DESC, t.id ASC"""
        ).fetchall()
    return [dict(r) for r in rows]


def create_team_member(payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    contact_number = str(payload.get("contact_number") or payload.get("phone") or "").strip()
    if not name:
        raise ValueError("name is required")
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO team_members (name, contact_number, role, email, is_active, assigned_count, created_at)
               VALUES (?, ?, ?, ?, 1, 0, ?)""",
            (
                name,
                contact_number or "n/a",
                str(payload.get("role") or "all").strip(),
                str(payload.get("email") or "").strip() or None,
                now_iso(),
            ),
        )
        return dict(conn.execute("SELECT * FROM team_members WHERE id = ?", (cur.lastrowid,)).fetchone())


def update_team_member(member_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    allowed = {"name", "contact_number", "role", "email", "is_active"}
    updates: list[str] = []
    params: list[Any] = []
    for k, v in patch.items():
        if k in allowed:
            if k == "is_active":
                v = 1 if v else 0
            updates.append(f"{k} = ?")
            params.append(v)
    if updates:
        params.append(member_id)
        with get_conn() as conn:
            conn.execute(f"UPDATE team_members SET {', '.join(updates)} WHERE id = ?", params)
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM team_members WHERE id = ?", (member_id,)).fetchone()
    if not row:
        raise KeyError("Team member not found")
    return dict(row)


def remove_team_member(member_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("UPDATE businesses SET assigned_member_id = NULL, assigned_member_name = NULL WHERE assigned_member_id = ?", (member_id,))
        conn.execute("UPDATE oa_leads SET owner_member_id = NULL WHERE owner_member_id = ?", (member_id,))
        conn.execute("DELETE FROM team_members WHERE id = ?", (member_id,))
    return {"deleted": member_id}


def sync_places_to_crm() -> dict[str, Any]:
    """Mirror Google Maps scraped places into CRM businesses."""
    created = 0
    with get_conn() as conn:
        places = conn.execute("SELECT * FROM places ORDER BY scraped_at DESC LIMIT 500").fetchall()
        for p in places:
            name = (p["name"] or "").strip()
            if not name:
                continue
            exists = conn.execute("SELECT id FROM businesses WHERE name = ?", (name,)).fetchone()
            if exists:
                continue
            conn.execute(
                """INSERT INTO businesses
                   (name, website, updated_at, notes, outreach_status, location, source,
                    category, phone, email, lead_score, opportunity_score, raw_data)
                   VALUES (?, ?, ?, ?, 'New', ?, 'google_maps', ?, ?, ?, 0, 0, ?)""",
                (
                    name,
                    p["website"],
                    now_iso(),
                    p["description"] or "",
                    p["address"] or "",
                    p["primary_type"] or "",
                    p["phone"] or "",
                    p["email"] or "",
                    json.dumps(dict(p)),
                ),
            )
            created += 1
    return {"synced": created}
