"""Unified FastAPI application for Cognivelle Command Center.

Serves all REST endpoints under ``/api/*`` and serves the built React SPA
from ``web/dist`` when present.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import agent_chat, crm, jobs, legacy_import, outreach, services, settings, social_search
from .db import REPO_DIR, get_db_path, init_unified_db

WEB_DIST = REPO_DIR / "web" / "dist"

app = FastAPI(title="Cognivelle Command Center API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    init_unified_db()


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


# --- Remote Jobs ---
@app.get("/api/jobs")
def get_jobs(
    search: str = "",
    status: str = "",
    source: str = "",
    cv: str = "",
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
        return jobs.draft_job_email(lead_id, custom_note=str((payload or {}).get("note") or ""))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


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


# --- Outreach & Unified Review Queue ---
@app.get("/api/outreach/queue")
def get_outreach_queue() -> dict[str, Any]:
    return outreach.get_unified_queue()


@app.patch("/api/outreach/job-emails/{email_id}")
def patch_job_email(email_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return outreach.update_job_email(email_id, payload)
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
