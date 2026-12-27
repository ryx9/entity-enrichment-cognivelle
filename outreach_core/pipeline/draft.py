import json
import logging
import sqlite3
from collections import Counter
from contextlib import AsyncExitStack, closing
from pathlib import Path
from time import time

import yaml
from pydantic import BaseModel

from outreach_core.db import connect, init_db, preview_db
from outreach_core.llm.groq_pool import GroqOutputError, GroqPool, context_capacity
from outreach_core.models import Config, RoleType
from outreach_core.pipeline.dedupe import contact_block_reason, expire_listings
from outreach_core.pipeline.eligibility import role_restriction
from outreach_core.pipeline.normalize import usable_contact
from outreach_core.pipeline.score import Candidate, remote_rejection
from outreach_core.pipeline.screen import lead_rows, load_candidate
from outreach_core.pipeline.validate import Draft, Judgment, validate_draft

logger = logging.getLogger(__name__)
PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
MAX_GENERATIONS = 3
JUDGE_DRAFT_ALLOWANCE = 1000


class ManualDraft(ValueError):
    pass


class Profile(BaseModel):
    role_type: RoleType
    name: str = ""
    summary: str = ""


def load_draft_profile(directory: Path, role: str | None) -> Profile:
    if role not in {"ai_ml", "web", "general"}:
        raise ManualDraft("No valid CV selected")
    try:
        path = directory / f"{role}.profile.yaml"
        profile = Profile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, yaml.YAMLError):
        raise ManualDraft("Fill in the selected CV profile") from None
    if profile.role_type != role:
        raise ManualDraft("Selected CV profile has a mismatched role_type")
    return profile


def excerpt(text: str, budget: int) -> str:
    raw = " ".join(text.split()).encode()
    if len(raw) <= budget:
        return raw.decode()
    truncated = raw[:budget].decode(errors="ignore")
    return truncated.rsplit(" ", 1)[0] if " " in truncated else ""


def evidence_packet(
    candidate: Candidate, company_text: str, profile: Profile, budget: int,
) -> str:
    title = {
        "web": "developer", "ai_ml": "AI engineer", "general": "automation developer",
    }[profile.role_type]
    base = (
        f"Company: {candidate.company}\nRole: {excerpt(candidate.role, 120)}\n"
        f"Candidate name: {excerpt(profile.name, 100)}\n"
        f"Candidate introduction: passionate {title}\n"
        f"Candidate background: {excerpt(profile.summary, 200)}\n"
    )
    room = budget - len(base.encode()) - 32
    if room < 120:
        raise ManualDraft("Configured input budget is too small for the evidence")
    listing = excerpt(candidate.raw_text, room // 2 if company_text else room)
    company = excerpt(company_text, room - len(listing.encode()))
    return f"{base}Listing: {listing}\nCompany site: {company}"


async def generate_draft(
    pool: GroqPool, config: Config, candidate: Candidate, profile: Profile, company_text: str,
    draft_prompt: str, judge_prompt: str,
) -> tuple[Draft | None, int, str]:
    draft_limit = context_capacity(config.groq, Draft, draft_prompt)
    judge_limit = context_capacity(config.groq, Judgment, judge_prompt)
    packet = evidence_packet(
        candidate, company_text, profile,
        min(draft_limit - 180, judge_limit - JUDGE_DRAFT_ALLOWANCE),
    )
    issue = ""
    for attempt in range(1, MAX_GENERATIONS + 1):
        context = packet + (f"\nCorrection: {issue}" if issue else "")
        try:
            reply = await pool.complete(
                Draft, tier="large", instructions=draft_prompt, context=context,
                truncate_context=False,
            )
        except GroqOutputError:
            issue = "Return the requested JSON object with an email subject and body"
            continue
        draft = reply.model_copy(update={
            "subject": reply.subject.strip(" "), "body": reply.body.strip(),
        })
        problems = validate_draft(draft, candidate.company)
        if problems:
            issue = problems[0]
            logger.info("Draft validation id=%s attempt=%d issue=%s", candidate.id, attempt, issue)
            continue
        judge_context = f"{packet}\nEmail to audit: {json.dumps(draft.model_dump(), ensure_ascii=False)}"
        if len(judge_context.encode()) > judge_limit:
            issue = "Use shorter sentences so the full email and evidence can be audited"
            continue
        try:
            verdict = await pool.complete(
                Judgment, tier="large", instructions=judge_prompt, context=judge_context,
                truncate_context=False,
            )
        except GroqOutputError:
            issue = "The audit returned invalid output"
            continue
        if verdict.supported:
            return draft, attempt, ""
        # The judge sees untrusted content. Keep retry feedback independent of its prose.
        issue = "The factual audit failed. Use one directly supported claim per evidence excerpt."
        logger.info("Draft factual audit rejected id=%s attempt=%d", candidate.id, attempt)
    return None, MAX_GENERATIONS, issue


def store_result(
    db: sqlite3.Connection, row: sqlite3.Row, draft: Draft | None, attempts: int, reason: str,
) -> bool:
    with db:
        changed = db.execute(
            """UPDATE leads SET status = ? WHERE id = ? AND status = ? AND hash IS ?""",
            ("Draft ready" if draft else "Draft manual review", row["id"], row["status"], row["hash"]),
        ).rowcount
        if not changed:
            return False
        db.execute(
            """INSERT INTO draft_checks (lead_id, attempts, reason) VALUES (?, ?, ?)
               ON CONFLICT(lead_id) DO UPDATE SET attempts=excluded.attempts,
               reason=excluded.reason, checked_at=CURRENT_TIMESTAMP""",
            (row["id"], attempts, reason),
        )
        db.execute(
            "UPDATE emails SET status = 'Superseded' WHERE lead_id = ? AND status = 'Local draft'",
            (row["id"],),
        )
        if draft:
            db.execute(
                """INSERT INTO emails(lead_id,subject,original_body,kind,status)
                   VALUES (?,?,?,'initial','Local draft')""",
                (row["id"], draft.subject, draft.body),
            )
    return True


async def draft_leads(
    config: Config, *, profile_directory: Path, apply: bool = False, limit: int = 20,
    retry_manual: bool = False, pool: GroqPool | None = None,
) -> dict[str, int]:
    if apply:
        init_db(config.database_path)
    db = connect(config.database_path) if apply else preview_db(config.database_path)
    stats: Counter[str] = Counter()
    with closing(db):
        with db:
            expire_listings(db, int(time()))
        statuses = ("Qualified", "Draft manual review") if retry_manual else ("Qualified",)
        rows = lead_rows(db, limit, statuses)
        if not rows:
            return {}
        draft_prompt = (PROMPTS / "draft.txt").read_text(encoding="utf-8").strip()
        judge_prompt = (PROMPTS / "judge.txt").read_text(encoding="utf-8").strip()
        async with AsyncExitStack() as stack:
            for row in rows:
                try:
                    candidate = load_candidate(row)
                    blocked = contact_block_reason(
                        db, lead_id=candidate.id, company=candidate.company, domain=candidate.domain,
                        email=candidate.contact_email, days=config.dedupe_window_days,
                    )
                    if blocked:
                        raise ManualDraft(blocked)
                    if rejection := remote_rejection(candidate, config):
                        raise ManualDraft(rejection.reason)
                    if reason := role_restriction(candidate.role, config.target_early_career, candidate.raw_text):
                        raise ManualDraft(reason)
                    if candidate.apply_through_source:
                        raise ManualDraft("Apply through the original listing source")
                    if not usable_contact(candidate.contact_email):
                        raise ManualDraft("The listing provides no usable application email")
                    profile = load_draft_profile(profile_directory, row["cv"])
                except ManualDraft as error:
                    if apply:
                        store_result(db, row, None, 0, str(error))
                    stats["manual_review"] += 1
                    continue
                except ValueError:
                    logger.warning("Could not load draft lead id=%s", row["id"])
                    stats["errors"] += 1
                    continue
                if not apply:
                    stats["would_generate"] += 1
                    continue
                if pool is None:
                    pool = await stack.enter_async_context(GroqPool(config.groq, config.database_path))
                try:
                    draft, attempts, reason = await generate_draft(
                        pool, config, candidate, profile, row["company_text"] or "",
                        draft_prompt, judge_prompt,
                    )
                except ManualDraft as error:
                    draft, attempts, reason = None, 0, str(error)
                except Exception as error:
                    logger.warning("Draft generation failed id=%s class=%s", row["id"], type(error).__name__)
                    stats["errors"] += 1
                    continue
                if store_result(db, row, draft, attempts, reason):
                    stats["ready" if draft else "manual_review"] += 1
    return dict(stats)
