"""Unified FastAPI application for Cognivelle Command Center.

Serves all REST endpoints under ``/api/*`` and serves the built React SPA
from ``web/dist`` when present.
"""

from __future__ import annotations

import csv
import io
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import (
    agent_chat,
    crm,
    delivery,
    enrichment,
    jobs,
    legacy_import,
    outreach,
    pipeline,
    scheduler,
    services,
    settings,
    social_search,
)
from .db import REPO_DIR, get_db_path, init_unified_db

WEB_DIST = REPO_DIR / "web" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_unified_db()
    import os
    if os.getenv("DISABLE_BACKGROUND_POLLER") != "1":
        scheduler.poller.start()
    try:
        yield
    finally:
        scheduler.poller.stop()


app = FastAPI(title="Cognivelle Command Center API", version="2.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "db_path": str(get_db_path())}


@app.get("/api/overview")
def overview() -> dict[str, Any]:
    return services.get_dashboard_overview()


# --- Settings & Solo/Team Mode ---
@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return settings.get_workspace_settings()


@app.patch("/api/settings")
def patch_settings(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return settings.update_workspace_settings(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --- CV Profiles ---
@app.get("/api/profiles")
def get_profiles() -> list[dict[str, Any]]:
    return settings.list_cv_profiles()


@app.put("/api/profiles/{role_type}")
def put_profile(role_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return settings.save_cv_profile(role_type, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/profiles/{role_type}/pdf")
async def upload_profile_pdf(role_type: str, file: UploadFile = File(...)) -> dict[str, Any]:
    try:
        data = await file.read()
        if len(data) > 10 * 1024 * 1024:
            raise ValueError("PDF must be under 10 MB")
        return settings.save_cv_pdf(role_type, data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/profiles/{role_type}/pdf")
def download_profile_pdf(role_type: str) -> FileResponse:
    try:
        path = settings.get_cv_pdf_path(role_type)
        return FileResponse(str(path), media_type="application/pdf", filename=path.name)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# --- Remote Jobs ---
@app.get("/api/jobs")
def get_jobs(
    search: str = "",
    status: str = "",
    source: str = "",
    cv: str = "",
    apply_channel: str = "",
    min_fit: int | None = None,
    has_email: bool | None = None,
    owner_member_id: int | None = None,
    exclude_startups: bool = True,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    return jobs.list_job_leads(
        search=search,
        status=status,
        source=source,
        cv=cv,
        apply_channel=apply_channel,
        min_fit=min_fit,
        has_email=has_email,
        owner_member_id=owner_member_id,
        exclude_startups=exclude_startups,
        limit=limit,
        offset=offset,
    )


@app.get("/api/jobs/sources")
def job_sources() -> dict[str, Any]:
    return {"sources": list(jobs.ALL_SOURCES), "startup_sources": list(jobs.STARTUP_SOURCES)}


@app.get("/api/jobs/{lead_id}")
def get_job(lead_id: str) -> dict[str, Any]:
    try:
        return jobs.get_job_lead(lead_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/jobs")
def add_job(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return jobs.create_manual_job_lead(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/jobs/{lead_id}")
def patch_job(lead_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return jobs.update_job_lead(lead_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/jobs/poll")
def poll_jobs(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    sources = (payload or {}).get("sources")
    return jobs.poll_sources(sources=sources)


@app.post("/api/jobs/screen")
def screen_jobs(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    limit = int((payload or {}).get("limit", 40))
    return jobs.screen_pending_jobs(limit=limit)


@app.post("/api/jobs/{lead_id}/draft")
def draft_job(lead_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        body = payload or {}
        return jobs.draft_job_email_smart(
            lead_id,
            custom_note=str(body.get("note") or ""),
            use_ai=bool(body.get("use_ai", True)),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/api/jobs/{lead_id}")
def delete_job(lead_id: str) -> dict[str, Any]:
    return jobs.delete_job_lead(lead_id)


@app.post("/api/jobs/{lead_id}/classify")
def classify_job(lead_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        return jobs.classify_stored_job_lead(lead_id, use_ai=bool((payload or {}).get("use_ai", True)))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/jobs/batch-draft")
def batch_draft_jobs(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = payload or {}
    return jobs.batch_draft_qualified(limit=int(body.get("limit", 10)), use_ai=bool(body.get("use_ai", False)))


@app.post("/api/cycle/run")
def run_cycle(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    include_reddit = bool((payload or {}).get("include_reddit", True))
    return jobs.run_full_cycle(include_reddit=include_reddit)


@app.post("/api/pipeline/run")
def run_pipeline_endpoint(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = payload or {}
    return pipeline.run_unified_pipeline(
        poll_jobs=bool(body.get("poll_jobs", True)),
        screen_jobs=bool(body.get("screen_jobs", True)),
        auto_draft=bool(body.get("auto_draft", True)),
        auto_draft_limit=int(body.get("auto_draft_limit", 10)),
        include_reddit=bool(body.get("include_reddit", True)),
        include_facebook=bool(body.get("include_facebook", True)),
        use_ai_drafts=bool(body.get("use_ai_drafts", False)),
    )


@app.get("/api/pipeline/runs")
def list_pipeline_runs_endpoint(limit: int = 15) -> list[dict[str, Any]]:
    return pipeline.list_pipeline_runs(limit=limit)


@app.post("/api/db/reset")
def reset_db_endpoint(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    if not (payload or {}).get("confirm"):
        raise HTTPException(status_code=400, detail="Pass {\"confirm\": true} to wipe all leads and jobs.")
    return {"cleared": pipeline.reset_database_data()}


# --- Startups & Founder Discovery ---
@app.get("/api/startups")
def get_startups(bucket: str = "", search: str = "", limit: int = 120) -> dict[str, Any]:
    return jobs.list_startups(bucket=bucket, search=search, limit=limit)


@app.patch("/api/startups/{lead_id}")
def patch_startup(lead_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return jobs.update_startup_triage(lead_id, payload)


# --- Social Search (Reddit & Facebook) ---
@app.get("/api/social/posts")
def get_social_posts(platform: str = "", status: str = "", search: str = "", limit: int = 100) -> list[dict[str, Any]]:
    return social_search.list_social_posts(platform=platform, status=status, search=search, limit=limit)


@app.post("/api/social/reddit/search")
def reddit_search(payload: dict[str, Any]) -> dict[str, Any]:
    return social_search.search_reddit_live(
        subreddits=payload.get("subreddits"),
        keywords=payload.get("keywords"),
        query=str(payload.get("query") or ""),
        sort=str(payload.get("sort") or "new"),
        limit=int(payload.get("limit", 25)),
        save=bool(payload.get("save", True)),
    )


@app.post("/api/social/facebook/search")
def facebook_search(payload: dict[str, Any]) -> dict[str, Any]:
    return social_search.search_facebook_live(
        query=str(payload.get("query") or ""),
        keywords=payload.get("keywords"),
        max_results=int(payload.get("max_results", 10)),
        save=bool(payload.get("save", True)),
    )


@app.post("/api/social/import")
def social_import(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return social_search.import_social_post(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/social/posts/{post_id}/route")
def route_social(post_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return social_search.route_social_post(post_id, str(payload.get("target") or ""))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/social/posts/{post_id}")
def delete_social(post_id: str) -> dict[str, Any]:
    return social_search.delete_social_post(post_id)


@app.post("/api/social/posts/{post_id}/classify")
def classify_social_post(post_id: str) -> dict[str, Any]:
    try:
        return social_search.classify_stored_social_post(post_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/social/classify-pending")
def classify_pending_social(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    limit = int((payload or {}).get("limit", 12))
    return social_search.classify_pending_social_posts(limit=limit)


# --- Built-in Persistent Reddit & Facebook Poller ---
@app.get("/api/social/poller")
def get_social_poller_status() -> dict[str, Any]:
    return scheduler.poller.status()


@app.post("/api/social/poller/start")
def start_social_poller(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    interval = (payload or {}).get("interval_seconds")
    return scheduler.poller.start(interval_seconds=int(interval) if interval else None)


@app.post("/api/social/poller/stop")
def stop_social_poller() -> dict[str, Any]:
    return scheduler.poller.stop()


@app.post("/api/social/poller/run-now")
def run_social_poller_now() -> dict[str, Any]:
    return scheduler.poller.run_once()


# --- Enrichment, Website Crawler & Google Maps Discovery ---
@app.post("/api/enrichment/crawl")
def crawl_website(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return enrichment.crawl_website_contacts(str(payload.get("url") or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Website crawl failed: {exc}") from exc


@app.post("/api/discovery/maps")
def discovery_maps(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return enrichment.launch_maps_scrape(
            query=str(payload.get("query") or ""),
            city=str(payload.get("city") or ""),
            max_results=int(payload.get("max_results", 20)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --- Client CRM ---
@app.get("/api/crm/businesses")
def list_businesses(
    search: str = "",
    stage: str = "",
    source: str = "",
    assigned_member_id: int | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    return crm.list_businesses(
        search=search,
        stage=stage,
        source=source,
        assigned_member_id=assigned_member_id,
        limit=limit,
    )


@app.get("/api/crm/businesses/{business_id}")
def get_business(business_id: int) -> dict[str, Any]:
    try:
        return crm.get_business(business_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/crm/businesses")
def create_business(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return crm.create_business(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/crm/businesses/{business_id}")
def patch_business(business_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return crm.update_business(business_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/api/crm/businesses/{business_id}")
def delete_business(business_id: int) -> dict[str, Any]:
    return crm.remove_business(business_id)


@app.post("/api/crm/businesses/{business_id}/contacts")
def add_business_contact(business_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    return crm.add_contact(business_id, payload)


@app.delete("/api/crm/contacts/{contact_id}")
def delete_business_contact(contact_id: int) -> dict[str, Any]:
    return crm.remove_contact(contact_id)


@app.post("/api/crm/businesses/{business_id}/followups")
def add_business_followup(business_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    return crm.add_followup(business_id, payload)


@app.get("/api/followups")
def list_followups(status: str = "") -> list[dict[str, Any]]:
    return crm.list_all_followups(status=status)


@app.patch("/api/followups/{followup_id}")
def patch_followup(followup_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return crm.update_followup(followup_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/api/followups/{followup_id}")
def del_followup(followup_id: int) -> dict[str, Any]:
    return crm.delete_followup(followup_id)


@app.post("/api/crm/businesses/{business_id}/enrich")
def enrich_business(business_id: int) -> dict[str, Any]:
    try:
        return enrichment.enrich_and_score_business(business_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/crm/score-all")
def score_all_businesses() -> dict[str, Any]:
    return enrichment.score_all_unscored()


@app.post("/api/crm/sync-places")
def sync_places() -> dict[str, Any]:
    return crm.sync_places_to_crm()


# --- Team Management ---
@app.get("/api/team")
def get_team() -> list[dict[str, Any]]:
    return crm.list_team_members()


@app.post("/api/team")
def add_team_member(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return crm.create_team_member(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/team/{member_id}")
def patch_team_member(member_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return crm.update_team_member(member_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/api/team/{member_id}")
def delete_team_member(member_id: int) -> dict[str, Any]:
    return crm.remove_team_member(member_id)


@app.post("/api/team/{member_id}/test-whatsapp")
def test_team_whatsapp(member_id: int) -> dict[str, Any]:
    members = crm.list_team_members()
    member = next((m for m in members if m["id"] == member_id), None)
    if not member:
        raise HTTPException(status_code=404, detail="Team member not found")
    try:
        return delivery.send_whatsapp_gateway(
            member["contact_number"],
            f"Test alert from Cognivelle Command Center for {member['name']}.",
        )
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --- Outreach & Unified Review Queue ---
@app.get("/api/outreach/queue")
def get_outreach_queue() -> dict[str, Any]:
    q = outreach.get_unified_queue()
    q["smtp_configured"] = delivery.get_smtp_config()["configured"]
    return q


@app.patch("/api/outreach/job-emails/{email_id}")
def patch_job_email(email_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return outreach.update_job_email(email_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/outreach/job-emails/send-all")
def send_all_job_emails(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return delivery.send_all_pending_job_emails(limit=int((payload or {}).get("limit", 15)))


@app.post("/api/outreach/job-emails/{email_id}/send")
def send_job_email_endpoint(email_id: int) -> dict[str, Any]:
    try:
        return delivery.send_job_email_live(email_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/outreach/job-emails/{email_id}/followup")
def followup_job_email(email_id: int) -> dict[str, Any]:
    try:
        return delivery.queue_job_followup(email_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/outreach/client-emails")
def post_client_email(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return outreach.create_client_email_draft(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/outreach/client-emails/{draft_id}")
def patch_client_email(draft_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return outreach.update_client_email_draft(draft_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/outreach/client-emails/send-all")
def send_all_client_emails(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return delivery.send_all_pending_client_emails(limit=int((payload or {}).get("limit", 15)))


@app.post("/api/outreach/client-emails/{draft_id}/send")
def send_client_email_endpoint(draft_id: str) -> dict[str, Any]:
    try:
        return delivery.send_client_email_live(draft_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/outreach/whatsapp")
def post_wa(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return outreach.create_wa_draft(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/outreach/whatsapp/{draft_id}")
def patch_wa(draft_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return outreach.update_wa_draft(draft_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/outreach/whatsapp/{draft_id}/send")
def send_wa_endpoint(draft_id: str) -> dict[str, Any]:
    try:
        return delivery.send_wa_draft_live(draft_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --- CSV Exports (replacing Google Sheets portability) ---
@app.get("/api/export/{dataset}")
def export_csv(dataset: str) -> StreamingResponse:
    if dataset == "jobs":
        rows = jobs.list_job_leads(limit=5000)["items"]
        cols = ["id", "company", "role", "source", "status", "fit", "cv", "contact_email", "location", "source_link", "created_at"]
    elif dataset == "startups":
        rows = jobs.list_startups(limit=5000)["items"]
        cols = ["id", "company", "role", "source", "bucket", "triage_status", "triage_notes", "domain", "source_link", "created_at"]
    elif dataset == "clients":
        rows = crm.list_businesses(limit=5000)["items"]
        cols = ["id", "name", "outreach_status", "lead_score", "location", "email", "phone", "website", "source", "assigned_member_name", "updated_at"]
    elif dataset == "social":
        rows = social_search.list_social_posts(limit=5000)
        cols = ["id", "platform", "community", "title", "author", "intent_score", "intent_label", "status", "routed_to", "url", "published_at"]
    elif dataset == "outreach":
        rows = outreach.get_unified_queue()["job_emails"]
        cols = ["id", "company", "role", "recipient", "cv", "kind", "status", "subject", "sent_at", "created_at"]
    else:
        raise HTTPException(status_code=404, detail=f"Unknown dataset: {dataset}")

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        writer.writerow(r)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="cognivelle_{dataset}.csv"'},
    )


@app.post("/api/outreach/suppression")
def post_suppression(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return outreach.add_suppression(str(payload.get("value") or ""), str(payload.get("reason") or "Manual blacklist"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/outreach/suppression/{value:path}")
def del_suppression(value: str) -> dict[str, Any]:
    return outreach.remove_suppression(value)


# --- Legacy Import (from outreach-agent/outreach.db) ---
@app.get("/api/import/legacy/preview")
def preview_legacy(path: str | None = None) -> dict[str, Any]:
    try:
        return legacy_import.preview_legacy_db(path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/import/legacy")
def run_legacy_import(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    path = (payload or {}).get("path")
    try:
        return legacy_import.import_legacy_db(path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# --- System Services, Logs & AI Chat ---
@app.get("/api/services")
def list_services() -> dict[str, Any]:
    return services.get_services()


@app.post("/api/services/{service_name}/{action}")
def manage_service(service_name: str, action: str) -> dict[str, Any]:
    try:
        return services.control_service(service_name, action)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/services/{service_name}/logs")
def service_logs(service_name: str, lines: int = 80) -> dict[str, Any]:
    return {"service": service_name, "log": services.get_service_log(service_name, lines=lines)}


@app.get("/api/tool-runs")
def tool_runs(limit: int = 50) -> list[dict[str, Any]]:
    return services.list_tool_runs(limit=limit)


@app.post("/api/agent/chat")
def agent_chat_endpoint(payload: dict[str, Any]) -> dict[str, Any]:
    msgs = payload.get("messages") or []
    return agent_chat.chat_with_assistant(msgs)


# --- Static SPA serving in production ---
if WEB_DIST.exists():
    assets_dir = WEB_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> FileResponse:
        candidate = WEB_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(WEB_DIST / "index.html"))
