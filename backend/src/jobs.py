"""Remote Jobs & Startup Discovery engine (zero Google Sheets!).

Reuses ``outreach_core.sources`` adapters directly and stores everything in
the unified SQLite database under ``oa_*`` tables.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import uuid
from collections import Counter
from time import time
from typing import Any

import httpx

from .db import REPO_DIR, get_conn, now_iso
from .settings import get_workspace_settings, list_cv_profiles

if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

from outreach_core.sources.ats import ats_jobs
from outreach_core.sources.discovery import funding_news, product_hunt, yc_launches
from outreach_core.sources.feeds import BOARDS, board_jobs, wwr_jobs
from outreach_core.sources.hn import hiring_jobs, show_hn
from outreach_core.sources.job_http import USER_AGENT, JobHTTP, SourceError
from outreach_core.sources.job_types import JobLead

STARTUP_SOURCES = ("show_hn", "yc_launches", "funding_news", "product_hunt")
ALL_SOURCES = (
    "hn",
    "remoteok",
    "wwr",
    "remotive",
    "himalayas",
    "jobicy",
    "arbeitnow",
    "show_hn",
    "funding_news",
    "yc_launches",
    "product_hunt",
    "greenhouse",
    "lever",
    "ashby",
)


def _domain_from_url(url: str | None) -> str:
    if not url:
        return ""
    m = re.match(r"https?://(?:www\.)?([^/:?#]+)", url.strip(), re.I)
    return m.group(1).lower() if m else ""


def _signature(company: str, role: str, domain: str) -> str:
    norm = re.sub(r"\s+", " ", f"{company}|{role}|{domain}".lower()).strip()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24]


def _classify_startup_bucket(source: str, text: str) -> str:
    if source in ("yc_launches", "funding_news", "product_hunt"):
        return "founder_outreach"
    lower = (text or "").lower()
    # Reject hobby, toy, tutorial, blog, awesome-list, and personal scripts
    noise_signals = (
        "side project", "weekend project", "personal project", "hobby project",
        "just for fun", "learning project", "i made a", "toy ", "clone of",
        "dotfiles", "cheat sheet", "cheatsheet", "awesome ", "awesome-",
        "blog post", "tutorial", "open-source alternative i wrote", "my portfolio",
        "wordle", "tetris", "snake game", "pomodoro", "todo app", "cli tool for my",
        "chrome extension i made", "browser extension i built", "weekend hack",
    )
    if any(k in lower for k in noise_signals):
        return "personal_project"
    legit_signals = (
        "we built", "our platform", "our company", "customers", "pricing",
        "saas", "startup", "b2b", "teams", "api for", "enterprise", "revenue",
        "seed", "pre-seed", "raised", "y combinator", "yc ", "paid plan",
        "beta users", "production", "soc 2", "soc2", "workflow automation",
    )
    if any(k in lower for k in legit_signals):
        return "new_startup"
    return "unclear"


def _save_job_lead(conn, lead: JobLead, now_ts: int) -> bool:
    existing = conn.execute(
        "SELECT lead_id FROM oa_job_observations WHERE source = ? AND external_id = ?",
        (lead.source, lead.external_id),
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE oa_job_observations SET last_seen = ?, expires_at = ? WHERE source = ? AND external_id = ?",
            (now_ts, lead.expires_at, lead.source, lead.external_id),
        )
        return False

    by_link = conn.execute(
        "SELECT lead_id FROM oa_job_observations WHERE canonical_link = ? LIMIT 1",
        (lead.source_link,),
    ).fetchone()
    if by_link:
        return False

    lead_id = str(uuid.uuid4())
    sig = _signature(lead.company, lead.role, lead.domain)
    domain = lead.domain or _domain_from_url(lead.website or lead.source_link)
    status = "Startup discovery" if lead.source in STARTUP_SOURCES else "New"
    conn.execute(
        """INSERT INTO oa_leads
           (id, domain, company, role, source, hash, status, source_link, contact_email,
            location, apply_through_source, notes, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            lead_id,
            domain,
            lead.company[:200],
            (lead.role or "")[:200],
            lead.source,
            sig,
            status,
            lead.source_link,
            lead.contact_email or None,
            lead.location or None,
            1 if lead.apply_through_source else 0,
            (lead.raw_text or "")[:4000] if lead.raw_text else None,
            now_iso(),
        ),
    )
    payload_json = json.dumps(lead.model_dump())
    conn.execute(
        """INSERT INTO oa_job_observations
           (source, external_id, lead_id, canonical_link, signature, payload_json, first_seen, last_seen, expires_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            lead.source,
            lead.external_id,
            lead_id,
            lead.source_link,
            sig,
            payload_json,
            now_ts,
            now_ts,
            lead.expires_at,
        ),
    )
    if lead.source in STARTUP_SOURCES:
        bucket = _classify_startup_bucket(lead.source, f"{lead.company} {lead.role} {lead.raw_text}")
        conn.execute(
            """INSERT OR IGNORE INTO oa_startup_triage (lead_id, bucket, status, notes, updated_at)
               VALUES (?, ?, 'New', '', ?)""",
            (lead_id, bucket, now_iso()),
        )
    return True


def _fetch_source(http: JobHTTP, settings: dict[str, Any], source: str):
    if source in BOARDS:
        return board_jobs(http, source)
    if source in ("greenhouse", "lever", "ashby"):
        slugs = (settings.get("ats_company_slugs") or {}).get(source, [])
        return ats_jobs(http, source, slugs)
    if source == "product_hunt":
        return product_hunt(http, os.getenv("PRODUCT_HUNT_TOKEN", ""))
    adapters = {
        "hn": hiring_jobs,
        "wwr": wwr_jobs,
        "show_hn": show_hn,
        "yc_launches": yc_launches,
        "funding_news": funding_news,
    }
    return adapters[source](http)


def poll_sources(sources: list[str] | None = None, max_per_source: int = 12) -> dict[str, Any]:
    settings = get_workspace_settings()
    targets = sources or settings.get("enabled_sources", ["hn", "remoteok", "wwr"])
    targets = [s for s in dict.fromkeys(targets) if s in ALL_SOURCES]
    now_ts = int(time())
    summary: dict[str, dict[str, Any]] = {}

    with httpx.Client(
        headers={"User-Agent": USER_AGENT},
        timeout=15.0,
        follow_redirects=False,
    ) as client:
        http = JobHTTP(client)
        for src in targets:
            counts: Counter[str] = Counter()
            try:
                if src in ("greenhouse", "lever", "ashby") and not (settings.get("ats_company_slugs") or {}).get(src):
                    summary[src] = {"skipped": 1, "reason": "No board slugs configured"}
                    continue
                if src == "product_hunt" and not os.getenv("PRODUCT_HUNT_TOKEN"):
                    summary[src] = {"skipped": 1, "reason": "PRODUCT_HUNT_TOKEN not set"}
                    continue
                leads = list(_fetch_source(http, settings, src))[:max_per_source]
                with get_conn() as conn:
                    for lead in leads:
                        if lead.expires_at is not None and lead.expires_at <= now_ts:
                            counts["expired"] += 1
                            continue
                        if _save_job_lead(conn, lead, now_ts):
                            counts["new"] += 1
                        else:
                            counts["existing"] += 1
                    conn.execute(
                        """INSERT INTO oa_job_source_polls (source, last_poll)
                           VALUES (?, ?)
                           ON CONFLICT(source) DO UPDATE SET last_poll = excluded.last_poll""",
                        (src, now_ts),
                    )
                summary[src] = dict(counts)
            except (SourceError, httpx.HTTPError, Exception) as exc:
                summary[src] = {"errors": 1, "message": str(exc)[:180]}
    return {"polled_at": now_iso(), "results": summary}


_NON_DEV_TITLE_RE = re.compile(
    r"\b("
    r"account executive|sales|marketing|paid search|recruiter|talent acquisition|human resources|\bhr\b|"
    r"customer support|support specialist|customer success|legal|counsel|attorney|"
    r"finance|accountant|accounting|audit|bookkeeper|payroll|copywriter|content writer|seo|"
    r"social media|community manager|office manager|executive assistant|receptionist|"
    r"project manager|product manager|scrum master|business analyst|operations manager|"
    r"incident and security|security operations|soc analyst|network administrator|network engineer|"
    r"systems admin|sysadmin|monitoring engineer|implementation engineer|identity threat|"
    r"video editor|graphic designer|ui/ux designer|ux researcher|nurse|therapist|teacher|tutor|"
    r"planner|solutions specialist|reliability engineer"
    r")\b",
    re.I,
)

_SENIOR_TITLE_RE = re.compile(
    r"\b("
    r"senior|sr\.?|staff|principal|lead|manager|director|vp|vice president|"
    r"head of|chief|cto|ceo|coo|architect|founding|distinguished|fellow|"
    r"level\s*[3-9]|ii|iii|iv|v\b|mid[-\s]?senior|experienced"
    r")\b",
    re.I,
)

_HIGH_YOE_RE = re.compile(
    r"\b(?:[3-9]|1[0-9])\s*\+?\s*(?:years?|yrs?)(?:\s+of)?\s+(?:experience|exp|in|building|working|software|engineering|ml|ai|python|javascript|typescript|react)",
    re.I,
)

_ENTRY_DEV_TITLE_RE = re.compile(
    r"\b("
    r"ai|ml|machine learning|deep learning|data scien|llm|nlp|computer vision|mlops|rag|agentic|"
    r"software|developer|programmer|coder|full[\s-]?stack|front[\s-]?end|back[\s-]?end|"
    r"web dev|python|typescript|javascript|react|next\.?js|fastapi|django|node\.?js|golang|rust|java|"
    r"ml engineer|ai engineer|software engineer|backend engineer|frontend engineer|data engineer"
    r")\b",
    re.I,
)


def score_heuristic(
    role: str,
    company: str,
    text: str,
    location: str,
    source: str,
    settings: dict[str, Any],
) -> tuple[int, str, str, str, int]:
    """Strict beginner/entry-level AI/ML & Software Development fit scorer."""
    role_kw = settings.get("role_keywords") or {}
    title_l = (role or "").lower()
    body_l = f"{company} {role} {text} {location}".lower()
    early_only = bool(settings.get("target_early_career", True))

    best_cv = "general"
    best_hits: list[str] = []
    best_weight = 0
    for cv_type in ("ai_ml", "web", "general"):
        kws = [str(k).lower() for k in role_kw.get(cv_type, [])]
        title_hits = [k for k in kws if k in title_l]
        body_hits = [k for k in kws if k in body_l and k not in title_hits]
        weight = len(title_hits) * 3 + len(body_hits)
        if weight > best_weight:
            best_weight = weight
            best_cv = cv_type
            best_hits = (title_hits + body_hits)[:6]

    # Hard gate 1: reject non-dev / non-AI/ML roles
    is_dev_title = bool(_ENTRY_DEV_TITLE_RE.search(title_l))
    if _NON_DEV_TITLE_RE.search(title_l):
        return (
            12,
            "Rejected: non-development / non-AI/ML role",
            best_cv,
            "Role outside AI/ML or software development",
            0,
        )
    if not is_dev_title:
        return (
            20,
            "Rejected: title does not match AI/ML or software development",
            best_cv,
            "Weak dev/AI/ML relevance",
            0,
        )

    # Hard gate 2: strictly beginner / entry-level when target_early_career is enabled
    if early_only:
        senior_match = _SENIOR_TITLE_RE.search(title_l)
        if senior_match:
            return (
                18,
                f"Rejected: senior/lead title ('{senior_match.group(0).strip()}') — entry-level filter active",
                best_cv,
                f"Filtered out senior role (would route to {best_cv})",
                1,
            )
        yoe_match = _HIGH_YOE_RE.search(text or "")
        if yoe_match:
            return (
                24,
                f"Rejected: requires 3+ years experience ('{yoe_match.group(0).strip()[:40]}')",
                best_cv,
                f"Filtered out 3+ YOE requirement (would route to {best_cv})",
                1,
            )

    score = 42 + min(38, best_weight * 5)
    reasons: list[str] = []

    if best_hits:
        reasons.append(f"Matched {best_cv}: {', '.join(best_hits[:4])}")
    else:
        reasons.append("Matched dev/AI/ML title")

    is_remote = 1
    remote_signals = ("remote", "worldwide", "anywhere", "global", "async", "wfh", "distributed")
    if any(s in body_l for s in remote_signals) or source in ("remoteok", "wwr", "remotive", "himalayas", "jobicy", "manual"):
        score += 12
        reasons.append("Remote eligible")
    else:
        is_remote = 0
        score -= 15
        reasons.append("No explicit remote signal")

    if early_only and re.search(r"\b(junior|jr\.?|intern|internship|entry|associate|new grad|early career|graduate|trainee|apprentice)\b", f"{title_l} {text[:400].lower()}"):
        score += 12
        reasons.append("Beginner / entry-level match")

    score = max(0, min(100, score))
    cv_reason = f"Selected {best_cv} CV based on {', '.join(best_hits[:3]) or 'dev/AI title'}"
    return score, "; ".join(reasons), best_cv, cv_reason, is_remote


def classify_apply_channel_heuristic(
    role: str,
    company: str,
    text: str,
    source: str,
) -> dict[str, str]:
    """Deterministic Personal vs Cognivelle classifier (zero-latency fallback)."""
    blob = f"{company} {role} {text}".lower()
    if source in STARTUP_SOURCES:
        return {
            "apply_channel": "cognivelle",
            "engagement_type": "founder_collab",
            "channel_reason": f"Startup launch / funding signal ({source}) — pitch Cognivelle collaboration",
            "classified_by": "heuristic",
        }

    agency_signals = (
        "contract", "contractor", "freelance", "consulting", "consultant",
        "agency", "vendor", "b2b", "project-based", "project based", "fixed price",
        "hourly", "build an mvp", "mvp", "retainer", "outsource", "part-time contract",
    )
    part_time_signals = ("part-time", "part time", "20 hrs", "20 hours", "15 hours", "flexible hours")
    full_time_signals = ("full-time", "full time", "salaried", "w-2", "w2", "benefits", "equity", "401k", "pto", "permanent")

    if any(k in blob for k in agency_signals):
        eng = "contract" if "contract" in blob else "freelance" if "freelance" in blob else "agency_project"
        return {
            "apply_channel": "cognivelle",
            "engagement_type": eng,
            "channel_reason": f"Contract/freelance/project signal detected ({eng}) — pitch via Cognivelle",
            "classified_by": "heuristic",
        }
    if any(k in blob for k in part_time_signals):
        return {
            "apply_channel": "personal",
            "engagement_type": "part_time",
            "channel_reason": "Part-time employment role — apply personally",
            "classified_by": "heuristic",
        }
    if any(k in blob for k in full_time_signals):
        return {
            "apply_channel": "personal",
            "engagement_type": "full_time",
            "channel_reason": "Full-time employment role — apply personally with CV",
            "classified_by": "heuristic",
        }
    return {
        "apply_channel": "personal",
        "engagement_type": "full_time",
        "channel_reason": "Standard hiring post — default to personal application",
        "classified_by": "heuristic",
    }


def classify_apply_channel(
    role: str,
    company: str,
    text: str,
    source: str,
    *,
    use_ai: bool = True,
) -> dict[str, str]:
    """Classify whether a HN/board/startup lead should be applied personally or via Cognivelle."""
    fallback = classify_apply_channel_heuristic(role, company, text, source)
    if not use_ai:
        return fallback
    try:
        from .groq_client import call_groq_json

        prompt = (
            "Classify this job/startup lead for a solo AI & full-stack engineer who also runs a small studio called Cognivelle.\n"
            f"Source: {source}\nCompany: {company}\nRole/Title: {role}\nDetails: {text[:1000]}\n\n"
            "Rules:\n"
            "- 'personal': full-time, part-time, salaried, W-2, equity employee roles where an individual applies with a CV.\n"
            "- 'cognivelle': contract, freelance, consulting, agency, MVP build, B2B project, or Show HN/funding founder collaboration.\n\n"
            "Return strict JSON with keys:\n"
            "- apply_channel: 'personal' | 'cognivelle'\n"
            "- engagement_type: 'full_time' | 'part_time' | 'contract' | 'freelance' | 'agency_project' | 'founder_collab'\n"
            "- channel_reason: concise 1-sentence reason (max 140 chars)"
        )
        data, status = call_groq_json(prompt, max_tokens=180, temperature=0.1)
        if status != "ok" or not data:
            return {
                **fallback,
                "classified_by": "queued" if status == "rate_limited" else fallback["classified_by"],
            }
        ch = str(data.get("apply_channel") or "").lower()
        if ch not in ("personal", "cognivelle"):
            return fallback
        eng = str(data.get("engagement_type") or fallback["engagement_type"]).lower()
        if eng not in ("full_time", "part_time", "contract", "freelance", "agency_project", "founder_collab"):
            eng = fallback["engagement_type"]
        return {
            "apply_channel": ch,
            "engagement_type": eng,
            "channel_reason": str(data.get("channel_reason") or fallback["channel_reason"])[:240],
            "classified_by": "groq",
        }
    except Exception:
        return fallback


def classify_stored_job_lead(lead_id: str, use_ai: bool = True) -> dict[str, Any]:
    lead = get_job_lead(lead_id)
    cls = classify_apply_channel(
        lead.get("role") or "",
        lead.get("company") or "",
        lead.get("description") or lead.get("notes") or "",
        lead.get("source") or "",
        use_ai=use_ai,
    )
    with get_conn() as conn:
        conn.execute(
            """UPDATE oa_leads
               SET apply_channel = ?, engagement_type = ?, channel_reason = ?, classified_by = ?
               WHERE id = ?""",
            (cls["apply_channel"], cls["engagement_type"], cls["channel_reason"], cls["classified_by"], lead_id),
        )
    return get_job_lead(lead_id)


def screen_pending_jobs(limit: int = 40) -> dict[str, Any]:
    settings = get_workspace_settings()
    threshold = int(settings.get("fit_threshold", 58))
    counts: Counter[str] = Counter()

    with get_conn() as conn:
        rows = conn.execute(
            """SELECT l.*, o.payload_json
               FROM oa_leads l
               LEFT JOIN oa_job_observations o ON o.lead_id = l.id
               WHERE l.status IN ('New', 'Pending screen')
                 AND l.source NOT IN ('show_hn', 'yc_launches', 'funding_news', 'product_hunt')
               ORDER BY (l.source = 'manual') DESC, l.created_at DESC
               LIMIT ?""",
            (limit,),
        ).fetchall()

        for r in rows:
            raw_text = r["notes"] or ""
            if r["payload_json"]:
                try:
                    raw_text = json.loads(r["payload_json"]).get("raw_text") or raw_text
                except json.JSONDecodeError:
                    pass
            fit, score_reason, cv, cv_reason, is_remote = score_heuristic(
                r["role"] or "",
                r["company"] or "",
                raw_text,
                r["location"] or "",
                r["source"] or "",
                settings,
            )
            passed = fit >= threshold and bool(is_remote)
            if passed:
                cls = classify_apply_channel(
                    r["role"] or "",
                    r["company"] or "",
                    raw_text,
                    r["source"] or "",
                    use_ai=True,
                )
                status = "Qualified" if r["contact_email"] else "No contact email"
            else:
                cls = {
                    "apply_channel": "",
                    "engagement_type": "",
                    "channel_reason": "Skipped by strict entry-level AI/ML & dev filter",
                    "classified_by": "heuristic",
                }
                status = "Skipped"
            conn.execute(
                """UPDATE oa_leads
                   SET fit = ?, cv = ?, status = ?,
                       apply_channel = ?, engagement_type = ?, channel_reason = ?, classified_by = ?
                   WHERE id = ?""",
                (
                    fit,
                    cv,
                    status,
                    cls["apply_channel"],
                    cls["engagement_type"],
                    cls["channel_reason"],
                    cls["classified_by"],
                    r["id"],
                ),
            )
            conn.execute(
                """INSERT INTO oa_lead_assessments (lead_id, score_reason, cv_reason, company_text, is_remote, assessed_at)
                   VALUES (?, ?, ?, '', ?, ?)
                   ON CONFLICT(lead_id) DO UPDATE SET
                     score_reason = excluded.score_reason,
                     cv_reason = excluded.cv_reason,
                     is_remote = excluded.is_remote,
                     assessed_at = excluded.assessed_at""",
                (r["id"], score_reason, cv_reason, is_remote, now_iso()),
            )
            counts[status] += 1
    return {"screened": sum(counts.values()), "breakdown": dict(counts)}


def create_manual_job_lead(payload: dict[str, Any]) -> dict[str, Any]:
    company = str(payload.get("company") or "").strip()
    if not company:
        raise ValueError("company is required")
    role = str(payload.get("role") or payload.get("role_hint") or "").strip() or "Developer"
    contact_email = str(payload.get("contact_email") or "").strip()
    source_link = str(payload.get("source_link") or payload.get("website") or "").strip()
    location = str(payload.get("location") or "Remote").strip()
    notes = str(payload.get("notes") or "").strip()
    owner_member_id = payload.get("owner_member_id")
    source = str(payload.get("source") or "manual").strip()

    settings = get_workspace_settings()
    fit, score_reason, cv, cv_reason, is_remote = score_heuristic(
        role, company, notes, location, source, settings
    )
    cls = classify_apply_channel(role, company, notes, source, use_ai=True)
    status = "Qualified" if fit >= int(settings.get("fit_threshold", 58)) else "New"
    if not contact_email and status == "Qualified":
        status = "No contact email"

    lead_id = str(uuid.uuid4())
    domain = _domain_from_url(source_link)
    with get_conn() as conn:
        if (
            not owner_member_id
            and settings.get("workspace_mode") == "team"
            and settings.get("auto_assign_team", True)
        ):
            rr = conn.execute(
                """SELECT id FROM team_members
                   WHERE is_active = 1
                   ORDER BY COALESCE(assigned_count, 0) ASC, COALESCE(last_assigned_at, '') ASC, id ASC
                   LIMIT 1"""
            ).fetchone()
            if rr:
                owner_member_id = rr["id"]
                conn.execute(
                    "UPDATE team_members SET assigned_count = COALESCE(assigned_count, 0) + 1, last_assigned_at = ? WHERE id = ?",
                    (now_iso(), owner_member_id),
                )
        conn.execute(
            """INSERT INTO oa_leads
               (id, domain, company, role, source, hash, status, fit, cv, owner_member_id,
                source_link, contact_email, location, apply_through_source, notes,
                apply_channel, engagement_type, channel_reason, classified_by, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)""",
            (
                lead_id,
                domain,
                company,
                role,
                source,
                _signature(company, role, domain),
                status,
                fit,
                cv,
                owner_member_id,
                source_link or None,
                contact_email or None,
                location,
                notes or None,
                cls["apply_channel"],
                cls["engagement_type"],
                cls["channel_reason"],
                cls["classified_by"],
                now_iso(),
            ),
        )
        conn.execute(
            """INSERT INTO oa_lead_assessments (lead_id, score_reason, cv_reason, company_text, is_remote, assessed_at)
               VALUES (?, ?, ?, '', ?, ?)""",
            (lead_id, score_reason, cv_reason, is_remote, now_iso()),
        )
    return get_job_lead(lead_id)


def get_job_lead(lead_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            """SELECT l.*, a.score_reason, a.cv_reason, a.is_remote,
                      o.canonical_link, o.payload_json,
                      t.name AS owner_name
               FROM oa_leads l
               LEFT JOIN oa_lead_assessments a ON a.lead_id = l.id
               LEFT JOIN oa_job_observations o ON o.lead_id = l.id
               LEFT JOIN team_members t ON t.id = l.owner_member_id
               WHERE l.id = ?""",
            (lead_id,),
        ).fetchone()
    if not row:
        raise KeyError("Job lead not found")
    item = dict(row)
    raw_text = item.get("notes") or ""
    if item.get("payload_json"):
        try:
            payload = json.loads(item["payload_json"])
            raw_text = payload.get("raw_text") or raw_text
            if not item.get("source_link"):
                item["source_link"] = payload.get("source_link") or item.get("canonical_link")
        except json.JSONDecodeError:
            pass
    item["description"] = raw_text
    item.pop("payload_json", None)
    return item


def list_job_leads(
    *,
    search: str = "",
    status: str = "",
    source: str = "",
    cv: str = "",
    apply_channel: str = "",
    min_fit: int | None = None,
    has_email: bool | None = None,
    owner_member_id: int | None = None,
    exclude_startups: bool = True,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []

    if exclude_startups and not source:
        clauses.append("l.source NOT IN ('show_hn', 'yc_launches', 'funding_news', 'product_hunt')")
    if search:
        like = f"%{search}%"
        clauses.append("(l.company LIKE ? OR l.role LIKE ? OR l.domain LIKE ? OR l.location LIKE ?)")
        params.extend([like, like, like, like])
    if status:
        clauses.append("l.status = ?")
        params.append(status)
    if source:
        clauses.append("l.source = ?")
        params.append(source)
    if cv:
        clauses.append("l.cv = ?")
        params.append(cv)
    if apply_channel:
        clauses.append("l.apply_channel = ?")
        params.append(apply_channel)
    if min_fit is not None:
        clauses.append("COALESCE(l.fit, 0) >= ?")
        params.append(min_fit)
    if has_email is True:
        clauses.append("l.contact_email IS NOT NULL AND l.contact_email != ''")
    elif has_email is False:
        clauses.append("(l.contact_email IS NULL OR l.contact_email = '')")
    if owner_member_id is not None:
        clauses.append("l.owner_member_id = ?")
        params.append(owner_member_id)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM oa_leads l {where}", params).fetchone()[0]
        rows = conn.execute(
            f"""SELECT l.*, a.score_reason, a.cv_reason, a.is_remote,
                       t.name AS owner_name
                FROM oa_leads l
                LEFT JOIN oa_lead_assessments a ON a.lead_id = l.id
                LEFT JOIN team_members t ON t.id = l.owner_member_id
                {where}
                ORDER BY COALESCE(l.fit, -1) DESC, l.created_at DESC
                LIMIT ? OFFSET ?""",
            [*params, limit, offset],
        ).fetchall()
        sources_rows = conn.execute(
            "SELECT source, COUNT(*) AS cnt FROM oa_leads GROUP BY source ORDER BY cnt DESC"
        ).fetchall()
        status_rows = conn.execute(
            "SELECT status, COUNT(*) AS cnt FROM oa_leads GROUP BY status ORDER BY cnt DESC"
        ).fetchall()
        poll_rows = conn.execute("SELECT source, last_poll FROM oa_job_source_polls").fetchall()

    return {
        "total": total,
        "items": [dict(r) for r in rows],
        "facets": {
            "sources": [dict(r) for r in sources_rows],
            "statuses": [dict(r) for r in status_rows],
            "last_polls": {r["source"]: r["last_poll"] for r in poll_rows},
        },
    }


def update_job_lead(lead_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    allowed = {"status", "contact_email", "notes", "owner_member_id", "cv", "fit", "role", "location", "apply_channel", "engagement_type", "channel_reason"}
    updates: list[str] = []
    params: list[Any] = []
    for k, v in patch.items():
        if k in allowed:
            updates.append(f"{k} = ?")
            params.append(v)
    if not updates:
        return get_job_lead(lead_id)
    params.append(lead_id)
    with get_conn() as conn:
        conn.execute(f"UPDATE oa_leads SET {', '.join(updates)} WHERE id = ?", params)
    return get_job_lead(lead_id)


def list_startups(bucket: str = "", search: str = "", limit: int = 120) -> dict[str, Any]:
    clauses = ["l.source IN ('show_hn', 'yc_launches', 'funding_news', 'product_hunt')"]
    params: list[Any] = []
    if bucket:
        clauses.append("COALESCE(s.bucket, 'new_startup') = ?")
        params.append(bucket)
    if search:
        like = f"%{search}%"
        clauses.append("(l.company LIKE ? OR l.role LIKE ? OR l.domain LIKE ?)")
        params.extend([like, like, like])
    where = "WHERE " + " AND ".join(clauses)
    with get_conn() as conn:
        rows = conn.execute(
            f"""SELECT l.*,
                       COALESCE(s.bucket, 'new_startup') AS bucket,
                       COALESCE(s.status, 'New') AS triage_status,
                       COALESCE(s.notes, '') AS triage_notes,
                       s.updated_at AS triage_updated_at
                FROM oa_leads l
                LEFT JOIN oa_startup_triage s ON s.lead_id = l.id
                {where}
                ORDER BY l.created_at DESC
                LIMIT ?""",
            [*params, limit],
        ).fetchall()
        bucket_counts = conn.execute(
            """SELECT COALESCE(s.bucket, 'new_startup') AS bucket, COUNT(*) AS cnt
               FROM oa_leads l
               LEFT JOIN oa_startup_triage s ON s.lead_id = l.id
               WHERE l.source IN ('show_hn', 'yc_launches', 'funding_news', 'product_hunt')
               GROUP BY bucket"""
        ).fetchall()
    return {
        "items": [dict(r) for r in rows],
        "counts": {r["bucket"]: r["cnt"] for r in bucket_counts},
    }


def update_startup_triage(lead_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT bucket, status, notes FROM oa_startup_triage WHERE lead_id = ?",
            (lead_id,),
        ).fetchone()
        bucket = patch.get("bucket") or (cur["bucket"] if cur else "new_startup")
        status = patch.get("status") or (cur["status"] if cur else "New")
        notes = patch.get("notes") if patch.get("notes") is not None else (cur["notes"] if cur else "")
        conn.execute(
            """INSERT INTO oa_startup_triage (lead_id, bucket, status, notes, updated_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(lead_id) DO UPDATE SET
                 bucket = excluded.bucket,
                 status = excluded.status,
                 notes = excluded.notes,
                 updated_at = excluded.updated_at""",
            (lead_id, bucket, status, notes, now_iso()),
        )
    return {"lead_id": lead_id, "bucket": bucket, "status": status, "notes": notes}


def draft_job_email(lead_id: str, custom_note: str = "") -> dict[str, Any]:
    """Generate a tailored outreach/application email draft (template + CV profile)."""
    lead = get_job_lead(lead_id)
    settings = get_workspace_settings()
    cv_type = lead.get("cv") or "general"
    profiles = {p["role_type"]: p["profile"] for p in list_cv_profiles()}
    prof = profiles.get(cv_type) or profiles.get("general") or {}

    name = prof.get("name") or settings.get("operator_name") or "Applicant"
    summary = prof.get("summary") or "AI and full-stack developer building production web and automation systems."
    projects = prof.get("projects") or []
    proj_lines = []
    for p in projects[:2]:
        if isinstance(p, dict) and p.get("name"):
            line = f"- {p['name']}: {p.get('one_liner', '')}".strip()
            if p.get("link"):
                line += f" ({p['link']})"
            proj_lines.append(line)
    proj_block = "\n".join(proj_lines)
    role_label = lead.get("role") or "engineering collaboration"
    company = lead.get("company") or "your team"

    is_founder = lead.get("source") in STARTUP_SOURCES
    is_cognivelle = lead.get("apply_channel") == "cognivelle" or is_founder
    if is_cognivelle:
        studio = settings.get("workspace_name") or "Cognivelle"
        subject = f"{studio} x {company} — {role_label}"
        body = (
            f"Hi {company} team,\n\n"
            f"I saw {company}'s post regarding {role_label} and wanted to reach out from {studio}. "
            f"We help teams ship web apps, AI features, and automation systems fast without long hiring cycles.\n\n"
            f"A couple of relevant builds:\n{proj_block}\n\n"
            f"{custom_note + chr(10) + chr(10) if custom_note else ''}"
            f"If you're open to a focused contract or project partnership, I'd love to share a quick proposal.\n\n"
            f"Best,\n{name} · {studio}"
        )
    else:
        subject = f"Application: {role_label} at {company}"
        body = (
            f"Hi {company} hiring team,\n\n"
            f"I'm reaching out about the {role_label} role. I'm {name} — {summary}\n\n"
            f"Relevant work:\n{proj_block}\n\n"
            f"{custom_note + chr(10) + chr(10) if custom_note else ''}"
            f"I've attached my {cv_type.replace('_', '/').upper()} CV and would be glad to share a quick walkthrough "
            f"or answer any questions.\n\n"
            f"Best regards,\n{name}"
        )

    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO oa_emails
               (lead_id, subject, original_body, final_body, kind, status, recipient, cv, created_at)
               VALUES (?, ?, ?, ?, 'initial', 'Pending review', ?, ?, ?)""",
            (lead_id, subject, body, body, lead.get("contact_email") or "", cv_type, now_iso()),
        )
        conn.execute("UPDATE oa_leads SET status = 'Draft queued' WHERE id = ?", (lead_id,))
        draft_id = cur.lastrowid
    return {
        "id": draft_id,
        "lead_id": lead_id,
        "subject": subject,
        "body": body,
        "recipient": lead.get("contact_email") or "",
        "cv": cv_type,
        "status": "Pending review",
        "engine": "template",
    }


def draft_job_email_smart(lead_id: str, custom_note: str = "", use_ai: bool = True) -> dict[str, Any]:
    """Use Groq when configured & requested; gracefully fall back to CV template."""
    if not use_ai:
        return draft_job_email(lead_id, custom_note=custom_note)
    try:
        from .agent_chat import _find_groq_key

        api_key = _find_groq_key()
        if not api_key:
            return draft_job_email(lead_id, custom_note=custom_note)

        from groq import Groq

        lead = get_job_lead(lead_id)
        settings = get_workspace_settings()
        cv_type = lead.get("cv") or "general"
        profiles = {p["role_type"]: p["profile"] for p in list_cv_profiles()}
        prof = profiles.get(cv_type) or profiles.get("general") or {}
        name = prof.get("name") or settings.get("operator_name") or "Applicant"
        is_founder = lead.get("source") in STARTUP_SOURCES

        prompt = (
            f"Write a concise, genuine, human {'founder collaboration' if is_founder else 'remote job application'} email (max 140 words).\n"
            f"Sender: {name}\n"
            f"Bio: {prof.get('summary', '')}\n"
            f"Projects: {json.dumps((prof.get('projects') or [])[:2])}\n"
            f"Company: {lead.get('company')}\n"
            f"Role/Context: {lead.get('role')}\n"
            f"Extra context: {(lead.get('description') or lead.get('notes') or '')[:900]}\n"
            f"Operator note: {custom_note}\n"
            f"Output JSON with exact keys: subject, body. Mention attached CV. No placeholders."
        )
        client = Groq(api_key=api_key)
        model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
            max_tokens=450,
            response_format={"type": "json_object"},
        )
        parsed = json.loads(resp.choices[0].message.content or "{}")
        subject = str(parsed.get("subject") or "").strip()
        body = str(parsed.get("body") or "").strip()
        if not subject or not body:
            return draft_job_email(lead_id, custom_note=custom_note)

        with get_conn() as conn:
            cur = conn.execute(
                """INSERT INTO oa_emails
                   (lead_id, subject, original_body, final_body, kind, status, recipient, cv, created_at)
                   VALUES (?, ?, ?, ?, 'initial', 'Pending review', ?, ?, ?)""",
                (lead_id, subject, body, body, lead.get("contact_email") or "", cv_type, now_iso()),
            )
            conn.execute("UPDATE oa_leads SET status = 'Draft queued' WHERE id = ?", (lead_id,))
            draft_id = cur.lastrowid
        return {
            "id": draft_id,
            "lead_id": lead_id,
            "subject": subject,
            "body": body,
            "recipient": lead.get("contact_email") or "",
            "cv": cv_type,
            "status": "Pending review",
            "engine": "groq",
        }
    except Exception:
        return draft_job_email(lead_id, custom_note=custom_note)


def delete_job_lead(lead_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("DELETE FROM oa_leads WHERE id = ?", (lead_id,))
    return {"deleted": lead_id}


def batch_draft_qualified(limit: int = 10, use_ai: bool = False) -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id FROM oa_leads
               WHERE status = 'Qualified'
                 AND contact_email IS NOT NULL AND contact_email != ''
                 AND id NOT IN (SELECT lead_id FROM oa_emails)
               ORDER BY COALESCE(fit, 0) DESC, created_at DESC
               LIMIT ?""",
            (max(1, min(50, limit)),),
        ).fetchall()
    drafted = 0
    for r in rows:
        draft_job_email_smart(r["id"], use_ai=use_ai)
        drafted += 1
    return {"drafted": drafted}


def run_full_cycle(include_reddit: bool = True) -> dict[str, Any]:
    """One-click end-to-end discovery & scoring cycle."""
    from .social_search import search_reddit_live

    jobs_report = poll_sources()
    screen_report = screen_pending_jobs(limit=100)
    reddit_report: dict[str, Any] | None = None
    if include_reddit:
        reddit_report = search_reddit_live(save=True)
    return {
        "completed_at": now_iso(),
        "jobs": jobs_report,
        "screen": screen_report,
        "reddit": {"count": reddit_report.get("count", 0), "error": reddit_report.get("error")} if reddit_report else None,
    }
