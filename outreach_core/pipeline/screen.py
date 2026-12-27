import logging
import sqlite3
from collections import Counter
from contextlib import AsyncExitStack, closing
from pathlib import Path
from time import time

import dns.resolver
import httpx

from outreach_core.db import connect, init_db, preview_db
from outreach_core.llm.groq_pool import GroqPool
from outreach_core.models import Config
from outreach_core.pipeline.cv_select import CVChoice, keyword_evidence, select_cv
from outreach_core.pipeline.dedupe import contact_block_reason, expire_listings
from outreach_core.pipeline.eligibility import role_restriction
from outreach_core.pipeline.enrich import WebsiteEnricher, company_text
from outreach_core.pipeline.normalize import usable_contact
from outreach_core.pipeline.score import (
    SCORE_PROMPT,
    Candidate,
    Score,
    profile_context,
    remote_rejection,
    score_lead,
)
from outreach_core.sources.job_types import JobLead
from outreach_core.sources.sheet import LeadInput

logger = logging.getLogger(__name__)


def lead_rows(
    db: sqlite3.Connection, limit: int, statuses: tuple[str, ...],
) -> list[sqlite3.Row]:
    db.row_factory = sqlite3.Row
    placeholders = ",".join("?" for _ in statuses)
    return db.execute(
        f"""SELECT leads.*, sheet_inputs.payload_json AS sheet_payload,
                   lead_assessments.company_text, lead_assessments.cv_reason,
                  (SELECT payload_json FROM job_observations
                   WHERE job_observations.lead_id = leads.id AND payload_json != '{{}}'
                         AND (expires_at IS NULL OR expires_at > unixepoch())
                   ORDER BY (source = leads.source) DESC, last_seen DESC, source, external_id
                   LIMIT 1) AS job_payload
           FROM leads LEFT JOIN sheet_inputs ON sheet_inputs.lead_id = leads.id
           LEFT JOIN lead_assessments ON lead_assessments.lead_id = leads.id
           WHERE status IN ({placeholders})
           ORDER BY (leads.source = 'sheet') DESC, created_at, id LIMIT ?""",
        (*statuses, limit),
    ).fetchall()


def pending_rows(db: sqlite3.Connection, limit: int) -> list[sqlite3.Row]:
    return lead_rows(db, limit, ("Imported",))


def load_candidate(row: sqlite3.Row) -> Candidate:
    data = {
        "id": row["id"], "company": row["company"], "domain": row["domain"],
        "role": row["role"] or "", "source": row["source"], "first_seen": row["created_at"],
        "website": f"https://{row['domain']}" if row["domain"] else "",
    }
    if row["sheet_payload"]:
        sheet = LeadInput.model_validate_json(row["sheet_payload"])
        data.update(
            remote=True, website=sheet.website.strip(), contact_name=sheet.contact_name.strip(),
            contact_email=sheet.contact_email.strip(), source_link=sheet.source_link,
            raw_text=sheet.notes,
        )
    elif row["job_payload"]:
        job = JobLead.model_validate_json(row["job_payload"])
        data.update(
            role=job.role, remote=job.remote, source_link=job.source_link, location=job.location,
            raw_text=job.raw_text, contact_email=job.contact_email,
            apply_through_source=job.apply_through_source,
        )
    else:
        raise ValueError("Lead has no active source payload")
    return Candidate.model_validate(data)


def store_assessment(
    db: sqlite3.Connection, row: sqlite3.Row, status: str,
    score: Score, cv: CVChoice | None, text: str,
) -> bool:
    with db:
        result = db.execute(
            """UPDATE leads SET status = ?, fit = ?, cv = ?
               WHERE id = ? AND status = ? AND hash IS ?""",
            (status, score.fit, cv.role_type if cv else None, row["id"], row["status"], row["hash"]),
        )
        if not result.rowcount:
            return False
        db.execute(
            """INSERT INTO lead_assessments (lead_id, score_reason, cv_reason, company_text, is_remote)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(lead_id) DO UPDATE SET score_reason=excluded.score_reason,
               cv_reason=excluded.cv_reason, company_text=excluded.company_text,
               is_remote=excluded.is_remote, assessed_at=CURRENT_TIMESTAMP""",
            (row["id"], score.reason, cv.reason if cv else "", text, int(score.is_remote)),
        )
    return True


async def assess_pending(
    db: sqlite3.Connection, rows: list[sqlite3.Row], config: Config, *,
    pool: GroqPool | None, enrich: WebsiteEnricher | None, profiles: dict[str, str],
    instructions: str,
) -> dict[str, int]:
    stats: Counter[str] = Counter()
    for row in rows:
        try:
            lead = load_candidate(row)
            block = contact_block_reason(
                db, lead_id=lead.id, domain=lead.domain, company=lead.company,
                email=lead.contact_email, days=config.dedupe_window_days,
            )
            score = remote_rejection(lead, config)
            role_block = role_restriction(lead.role, config.target_early_career, lead.raw_text)
            text = ""
            cv = None
            if block:
                score = Score(fit=0, is_remote=False, role_type="general", reason=block)
                status = "Contact blocked"
            elif score is not None:
                status = "Not remote"
            elif role_block:
                score = Score(fit=0, is_remote=True, role_type="general", reason=role_block)
                status = "Low fit"
            elif not usable_contact(lead.contact_email):
                score = Score(fit=0, is_remote=lead.remote is True, role_type="general",
                              reason="The listing provides no usable application email")
                status = "No contact email"
            elif pool is not None and not any(profiles.values()):
                stats["missing_profiles"] += 1
                continue
            elif pool is None:
                preview = select_cv(keyword_evidence(lead.role, lead.raw_text, config.role_keywords))
                stats[f"preview_{preview.role_type}"] += 1
                continue
            else:
                text = company_text(db, lead.website, enrich)
                score = await score_lead(pool, lead, config, text, profiles, instructions)
                if not score.is_remote:
                    status = "Not remote"
                elif score.fit < config.fit_threshold:
                    status = "Low fit"
                else:
                    evidence = keyword_evidence(lead.role, lead.raw_text, config.role_keywords)
                    cv = select_cv(evidence, score.role_type)
                    status = "Apply on source" if lead.apply_through_source else "Qualified"
            outcome = status.lower().replace(" ", "_")
            if pool is not None and not store_assessment(db, row, status, score, cv, text):
                outcome = "changed"
        except Exception as error:
            logger.warning("Lead assessment failed id=%s error=%s", row["id"], type(error).__name__)
            stats["errors"] += 1
            continue
        stats[outcome] += 1
        logger.info("Lead assessment id=%s status=%s cv=%s", lead.id, outcome, cv.role_type if cv else "")
    return dict(stats)


async def screen_leads(
    config: Config, *, apply: bool = False, limit: int = 20, profile_directory: Path,
    pool: GroqPool | None = None,
) -> dict[str, int]:
    if apply:
        init_db(config.database_path)
    db = connect(config.database_path) if apply else preview_db(config.database_path)
    with closing(db):
        with db:
            expire_listings(db, int(time()))
        rows = pending_rows(db, limit)
        if not rows or not apply:
            return await assess_pending(
                db, rows, config, pool=None, enrich=None, profiles={}, instructions="",
            )
        profiles = profile_context(profile_directory)
        instructions = SCORE_PROMPT.read_text(encoding="utf-8").strip()
        with httpx.Client(trust_env=False, limits=httpx.Limits(max_keepalive_connections=0)) as client:
            enrich = WebsiteEnricher(client, dns.resolver.Resolver())
            async with AsyncExitStack() as stack:
                if pool is None:
                    pool = await stack.enter_async_context(GroqPool(config.groq, config.database_path))
                return await assess_pending(
                    db, rows, config, pool=pool, enrich=enrich, profiles=profiles,
                    instructions=instructions,
                )
