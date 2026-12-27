"""Unified 6-stage end-to-end BD & Remote Job pipeline orchestrator.

Stages:
  1. Poll enabled remote job & startup boards
  2. Strict entry-level AI/ML & software dev screening
  3. Personal vs Cognivelle apply-channel classification (handled inside screen)
  4. Auto-draft top qualified leads with contact emails
  5. Poll Reddit & Facebook (if search router configured) -> keyword filter -> Groq BD classifier
  6. Persist complete stage-by-stage telemetry in ``pipeline_runs``
"""

from __future__ import annotations

import json
import time
from typing import Any

from .db import get_conn, init_unified_db, now_iso
from .jobs import batch_draft_qualified, poll_sources, screen_pending_jobs
from .services import get_env_readiness
from .settings import get_workspace_settings
from .social_search import search_facebook_live, search_reddit_live


def run_unified_pipeline(
    *,
    poll_jobs: bool = True,
    screen_jobs: bool = True,
    auto_draft: bool = True,
    auto_draft_limit: int = 10,
    include_reddit: bool = False,
    include_facebook: bool = True,
    use_ai_drafts: bool = False,
) -> dict[str, Any]:
    started_at = now_iso()
    t0 = time.monotonic()
    stages: dict[str, Any] = {}
    errors: list[str] = []

    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO pipeline_runs (started_at, status, summary_json) VALUES (?, 'running', '{}')",
            (started_at,),
        )
        run_id = cur.lastrowid

    # Stage 1: Job & Startup board polling
    if poll_jobs:
        ts = time.monotonic()
        try:
            res = poll_sources()
            new_jobs = sum(int(v.get("new", 0)) for v in res["results"].values() if isinstance(v, dict))
            board_errors = [k for k, v in res["results"].items() if isinstance(v, dict) and v.get("errors")]
            stages["poll_jobs"] = {
                "ok": len(board_errors) == 0,
                "new_leads": new_jobs,
                "boards_polled": len(res["results"]),
                "board_errors": board_errors,
                "duration_ms": int((time.monotonic() - ts) * 1000),
            }
            if board_errors:
                errors.append(f"Board errors: {', '.join(board_errors)}")
        except Exception as exc:
            stages["poll_jobs"] = {"ok": False, "error": str(exc)[:200], "duration_ms": int((time.monotonic() - ts) * 1000)}
            errors.append(f"poll_jobs: {exc}")

    # Stage 2 & 3: Strict entry-level AI/ML & Dev screening + Personal/Cognivelle classification
    if screen_jobs:
        ts = time.monotonic()
        try:
            res = screen_pending_jobs(limit=150)
            stages["screen_and_classify"] = {
                "ok": True,
                "screened": res["screened"],
                "breakdown": res["breakdown"],
                "duration_ms": int((time.monotonic() - ts) * 1000),
            }
        except Exception as exc:
            stages["screen_and_classify"] = {"ok": False, "error": str(exc)[:200], "duration_ms": int((time.monotonic() - ts) * 1000)}
            errors.append(f"screen_and_classify: {exc}")

    # Stage 4: Auto-draft top qualified leads
    if auto_draft:
        ts = time.monotonic()
        try:
            res = batch_draft_qualified(limit=auto_draft_limit, use_ai=use_ai_drafts)
            stages["auto_draft"] = {
                "ok": True,
                "drafted": res["drafted"],
                "duration_ms": int((time.monotonic() - ts) * 1000),
            }
        except Exception as exc:
            stages["auto_draft"] = {"ok": False, "error": str(exc)[:200], "duration_ms": int((time.monotonic() - ts) * 1000)}
            errors.append(f"auto_draft: {exc}")

    # Stage 5a: Reddit Live -> Keyword Filter -> Groq BD Classifier
    settings = get_workspace_settings()
    if include_reddit:
        ts = time.monotonic()
        try:
            rd = search_reddit_live(
                subreddits=settings.get("reddit_subreddits"),
                keywords=settings.get("reddit_keywords"),
                limit=20,
                save=True,
            )
            ok = not rd.get("error")
            stages["reddit"] = {
                "ok": ok,
                "fetched": rd.get("count", 0),
                "groq_classified": rd.get("groq_classified", 0),
                "error": rd.get("error"),
                "duration_ms": int((time.monotonic() - ts) * 1000),
            }
            if rd.get("error"):
                errors.append(f"reddit: {rd['error']}")
        except Exception as exc:
            stages["reddit"] = {"ok": False, "error": str(exc)[:200], "duration_ms": int((time.monotonic() - ts) * 1000)}
            errors.append(f"reddit: {exc}")

    # Stage 5b: Retry queued Groq classifications + Facebook Live
    if include_facebook:
        ts = time.monotonic()
        readiness = get_env_readiness()
        if readiness.get("search_router"):
            queries = settings.get("facebook_queries") or []
            if queries:
                fb = search_facebook_live(query=queries[0], keywords=settings.get("reddit_keywords"), max_results=8, save=True)
                stages["facebook"] = {
                    "ok": not fb.get("error"),
                    "fetched": fb.get("count", 0),
                    "groq_classified": fb.get("groq_classified", 0),
                    "error": fb.get("error"),
                    "duration_ms": int((time.monotonic() - ts) * 1000),
                }
            else:
                stages["facebook"] = {"ok": True, "skipped": "No Facebook queries saved", "duration_ms": 0}
        else:
            stages["facebook"] = {"ok": True, "skipped": "No EXA/FIRECRAWL/TAVILY key configured", "duration_ms": 0}

    # Stage 5c: Retry any queued Groq social posts from earlier rate limits
    try:
        from .social_search import classify_pending_social_posts
        retried = classify_pending_social_posts(limit=6)
        if retried["processed"]:
            stages["groq_retry_queue"] = {"ok": True, **retried}
    except Exception:
        pass

    # Stage 6: Auto-send pending emails if auto_send_enabled AND SMTP is configured
    if settings.get("auto_send_enabled"):
        ts = time.monotonic()
        from .delivery import get_smtp_config, send_all_pending_client_emails, send_all_pending_job_emails
        if get_smtp_config()["configured"]:
            jr = send_all_pending_job_emails(limit=int(settings.get("daily_send_cap", 15)))
            cr = send_all_pending_client_emails(limit=10)
            stages["auto_send"] = {
                "ok": jr["failed"] == 0 and cr["failed"] == 0,
                "jobs_sent": jr["sent"],
                "clients_sent": cr["sent"],
                "duration_ms": int((time.monotonic() - ts) * 1000),
            }
        else:
            stages["auto_send"] = {"ok": True, "skipped": "SMTP not configured", "duration_ms": 0}

    finished_at = now_iso()
    duration_ms = int((time.monotonic() - t0) * 1000)
    status = "ok" if not errors else ("partial" if any(s.get("ok") for s in stages.values()) else "failed")
    summary = {"stages": stages, "errors": errors}

    with get_conn() as conn:
        conn.execute(
            """UPDATE pipeline_runs
               SET finished_at = ?, duration_ms = ?, status = ?, summary_json = ?
               WHERE id = ?""",
            (finished_at, duration_ms, status, json.dumps(summary), run_id),
        )

    return {
        "id": run_id,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_ms": duration_ms,
        "status": status,
        "stages": stages,
        "errors": errors,
    }


def list_pipeline_runs(limit: int = 15) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM pipeline_runs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        try:
            item["summary"] = json.loads(item.pop("summary_json", "{}"))
        except json.JSONDecodeError:
            item["summary"] = {}
        out.append(item)
    return out


def reset_database_data() -> dict[str, int]:
    """Wipe all leads, jobs, clients, drafts, follow-ups, and social posts cleanly."""
    tables = [
        "oa_emails",
        "oa_job_observations",
        "oa_lead_assessments",
        "oa_draft_checks",
        "oa_startup_triage",
        "oa_company_context",
        "oa_leads",
        "oa_job_source_polls",
        "social_posts",
        "followups",
        "email_drafts",
        "whatsapp_drafts",
        "contacts",
        "employees",
        "businesses",
        "leads",
        "places",
        "tool_runs",
        "pipeline_runs",
    ]
    cleared: dict[str, int] = {}
    with get_conn() as conn:
        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            for t in tables:
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)
                ).fetchone()
                if exists:
                    cur = conn.execute(f'DELETE FROM "{t}"')
                    cleared[t] = cur.rowcount
        finally:
            conn.execute("PRAGMA foreign_keys = ON")
    init_unified_db()
    return cleared
