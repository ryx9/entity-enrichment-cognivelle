import json
import sqlite3
from difflib import SequenceMatcher
from uuid import uuid4

from outreach_core.pipeline.normalize import canonical_url, identity
from outreach_core.sources.job_types import JobLead


def listing_signature(lead: JobLead) -> str:
    location = identity(lead.location)
    if location in {"", "worldwide", "anywhere", "anywhere in the world", "global", "remote"}:
        location = ""
    if lead.remote is None:
        return json.dumps(["discovery", identity(lead.company)], ensure_ascii=False)
    return json.dumps(
        ["job", identity(lead.company), identity(lead.role), location], ensure_ascii=False,
    )


def find_listing(
    db: sqlite3.Connection, lead: JobLead, link: str, signature: str,
) -> str | None:
    match = db.execute(
        """SELECT lead_id FROM job_observations
           WHERE source = ? AND external_id = ?""",
        (lead.source, lead.external_id),
    ).fetchone()
    if match:
        return match[0]
    match = db.execute(
        "SELECT lead_id FROM job_observations WHERE canonical_link = ? LIMIT 1", (link,),
    ).fetchone()
    if match:
        return match[0]

    # Consolidate only unambiguous cross-source matches. Distinct IDs on one
    # board can represent different vacancies with identical titles.
    candidates = db.execute(
        """SELECT DISTINCT lead_id FROM job_observations WHERE signature = ?
           AND NOT EXISTS (
               SELECT 1 FROM job_observations AS other
               WHERE other.lead_id = job_observations.lead_id AND other.source = ?
           )
           LIMIT 2""",
        (signature, lead.source),
    ).fetchall()
    return candidates[0][0] if len(candidates) == 1 else None


def save_listing(db: sqlite3.Connection, lead: JobLead, now: int) -> bool:
    link = canonical_url(lead.source_link)
    signature = listing_signature(lead)
    lead_id = find_listing(db, lead, link, signature)
    new = lead_id is None
    if lead_id is None:
        lead_id = str(uuid4())
        db.execute(
            """INSERT INTO leads (id, domain, company, role, source, status)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (lead_id, lead.domain, lead.company, lead.role, lead.source,
             "Discovered" if lead.remote is None else "Imported"),
        )
    else:
        db.execute(
            """UPDATE leads SET
                   domain = CASE WHEN domain = '' THEN ? ELSE domain END,
                   company = CASE WHEN source = ? THEN ? ELSE company END,
                   role = CASE WHEN source = ? THEN ? ELSE role END,
                   status = CASE WHEN status = 'Expired' THEN 'Imported' ELSE status END
               WHERE id = ? AND status IN ('Imported', 'Discovered', 'Expired')""",
            (lead.domain, lead.source, lead.company, lead.source, lead.role, lead_id),
        )
    db.execute(
        """INSERT INTO job_observations (
               source, external_id, lead_id, canonical_link, signature, payload_json,
               first_seen, last_seen, expires_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(source, external_id) DO UPDATE SET
               canonical_link = excluded.canonical_link, signature = excluded.signature,
               payload_json = excluded.payload_json, last_seen = excluded.last_seen,
               expires_at = excluded.expires_at""",
        (
            lead.source, lead.external_id, lead_id, link, signature, lead.model_dump_json(),
            now, now, lead.expires_at,
        ),
    )
    return new


def expire_listings(db: sqlite3.Connection, now: int) -> int:
    # Keep the source ID for deduplication while dropping expired listing text.
    db.execute(
        """UPDATE job_observations SET payload_json = '{}'
           WHERE expires_at <= ? AND payload_json != '{}'""",
        (now,),
    )
    expired = db.execute(
        """UPDATE leads SET status = 'Expired' WHERE status IN ('Imported', 'Qualified', 'Draft ready', 'Draft manual review')
           AND EXISTS (SELECT 1 FROM job_observations WHERE lead_id = leads.id)
           AND NOT EXISTS (
               SELECT 1 FROM job_observations WHERE lead_id = leads.id
                 AND (expires_at IS NULL OR expires_at > ?)
           )""",
        (now,),
    ).rowcount
    if expired:
        db.execute(
            """UPDATE emails SET status = 'Superseded' WHERE status = 'Local draft'
               AND lead_id IN (SELECT id FROM leads WHERE status = 'Expired')"""
        )
    return expired


def company_identity(value: str) -> str:
    fields = identity(value).split()
    while len(fields) > 1 and fields[-1] in {"inc", "llc", "ltd", "limited", "corp", "gmbh"}:
        fields.pop()
    return " ".join(fields)


def contact_block_reason(
    db: sqlite3.Connection, *, lead_id: str, domain: str, company: str, email: str, days: int,
    ignore_email_id: int | None = None,
) -> str | None:
    email = email.strip().lower()
    domain = domain.strip().lower().removeprefix("www.")
    if db.execute(
        "SELECT 1 FROM suppression WHERE lower(trim(value)) IN (?, ?) AND trim(value) != ''",
        (domain, email),
    ).fetchone():
        return "Contact email or domain is on the suppression list"
    contacted = db.execute(
        """SELECT DISTINCT leads.id, leads.domain, leads.company
           FROM emails JOIN leads ON leads.id = emails.lead_id
           WHERE emails.id IS NOT ? AND julianday(COALESCE(emails.sent_at,
                                    CASE WHEN emails.status='Sending' THEN emails.approved_at END))
                 >= julianday('now', ?)""",
        (ignore_email_id, f"-{days} days"),
    ).fetchall()
    if any(prior_id == lead_id or (domain and prior_domain.lower().removeprefix("www.") == domain)
           for prior_id, prior_domain, _ in contacted):
        return "Company was contacted within the deduplication window"
    key = company_identity(company)
    for _, _, prior_name in contacted:
        candidate = company_identity(prior_name)
        close = min(len(key), len(candidate)) >= 6 and (
            SequenceMatcher(None, key, candidate, autojunk=False).ratio() >= 0.92
        )
        if key and (key == candidate or close):
            return "Company name matches a recent contact"
    return None
