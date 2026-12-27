"""Background services monitor, logs, tool runs, and dashboard stats."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from .db import MCP_DIR, REPO_DIR, get_conn
from .settings import get_workspace_settings

if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

try:
    from mvp import scrapers_manager as _sm
except Exception:
    _sm = None


def get_env_readiness() -> dict[str, bool]:
    mcp_env = dotenv_values(MCP_DIR / ".env") if (MCP_DIR / ".env").exists() else {}
    agent_env = dotenv_values(REPO_DIR / "agent" / ".env") if (REPO_DIR / "agent" / ".env").exists() else {}
    root_env = dotenv_values(REPO_DIR / ".env") if (REPO_DIR / ".env").exists() else {}

    def has(*keys: str) -> bool:
        for k in keys:
            if os.getenv(k) or mcp_env.get(k) or agent_env.get(k) or root_env.get(k):
                return True
        return False

    return {
        "groq": has("GROQ_API_KEY", "GROQ_API_KEY_1", "GROQ_KEY_1"),
        "search_router": has("EXA_API_KEY", "FIRECRAWL_API_KEY", "TAVILY_API_KEY"),
        "smtp": has("SMTP_USERNAME", "SMTP_PASSWORD"),
        "product_hunt": has("PRODUCT_HUNT_TOKEN"),
    }


def get_services() -> dict[str, Any]:
    if _sm is None:
        return {"available": False, "services": {}}
    try:
        return {"available": True, "services": _sm.get_services_status()}
    except Exception as exc:
        return {"available": False, "services": {}, "error": str(exc)}


def control_service(service_name: str, action: str) -> dict[str, Any]:
    if _sm is None:
        raise RuntimeError("Scrapers manager is unavailable")
    if action == "start":
        return {"result": _sm.start_service(service_name)}
    if action == "stop":
        return {"result": _sm.stop_service(service_name)}
    if action == "start_all":
        return {"result": _sm.start_all_scrapers()}
    if action == "stop_all":
        return {"result": _sm.stop_all_scrapers()}
    raise ValueError("action must be start, stop, start_all, or stop_all")


def get_service_log(service_name: str, lines: int = 80) -> str:
    if _sm is None:
        return "Scrapers manager unavailable."
    try:
        return _sm.get_recent_log(service_name, lines=lines)
    except Exception as exc:
        return f"Unable to read log: {exc}"


def list_tool_runs(limit: int = 50) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM tool_runs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_dashboard_overview() -> dict[str, Any]:
    settings = get_workspace_settings()
    with get_conn() as conn:
        biz_total = conn.execute("SELECT COUNT(*) FROM businesses").fetchone()[0]
        biz_stages = {
            r[0]: r[1]
            for r in conn.execute(
                "SELECT COALESCE(outreach_status, 'New'), COUNT(*) FROM businesses GROUP BY COALESCE(outreach_status, 'New')"
            ).fetchall()
        }
        job_total = conn.execute(
            "SELECT COUNT(*) FROM oa_leads WHERE source NOT IN ('show_hn', 'yc_launches', 'funding_news', 'product_hunt')"
        ).fetchone()[0]
        job_qualified = conn.execute(
            "SELECT COUNT(*) FROM oa_leads WHERE status = 'Qualified' AND source NOT IN ('show_hn', 'yc_launches', 'funding_news', 'product_hunt')"
        ).fetchone()[0]
        job_no_email = conn.execute(
            "SELECT COUNT(*) FROM oa_leads WHERE status = 'No contact email'"
        ).fetchone()[0]
        jobs_personal = conn.execute(
            "SELECT COUNT(*) FROM oa_leads WHERE apply_channel = 'personal' AND source NOT IN ('show_hn', 'yc_launches', 'funding_news', 'product_hunt')"
        ).fetchone()[0]
        jobs_cognivelle = conn.execute(
            "SELECT COUNT(*) FROM oa_leads WHERE apply_channel = 'cognivelle' AND source NOT IN ('show_hn', 'yc_launches', 'funding_news', 'product_hunt')"
        ).fetchone()[0]
        startup_total = conn.execute(
            "SELECT COUNT(*) FROM oa_leads WHERE source IN ('show_hn', 'yc_launches', 'funding_news', 'product_hunt')"
        ).fetchone()[0]
        social_total = conn.execute("SELECT COUNT(*) FROM social_posts").fetchone()[0]
        social_high = conn.execute(
            "SELECT COUNT(*) FROM social_posts WHERE intent_label = 'high_intent' AND status = 'new'"
        ).fetchone()[0]
        pending_job_emails = conn.execute(
            "SELECT COUNT(*) FROM oa_emails WHERE status IN ('Pending review', 'Local draft')"
        ).fetchone()[0]
        pending_client_emails = conn.execute(
            "SELECT COUNT(*) FROM email_drafts WHERE status = 'pending'"
        ).fetchone()[0]
        pending_wa = conn.execute(
            "SELECT COUNT(*) FROM whatsapp_drafts WHERE status = 'pending'"
        ).fetchone()[0]
        sent_today = conn.execute(
            "SELECT COUNT(*) FROM oa_emails WHERE sent_at IS NOT NULL AND date(sent_at) = date('now')"
        ).fetchone()[0]
        team_count = conn.execute(
            "SELECT COUNT(*) FROM team_members WHERE is_active = 1"
        ).fetchone()[0]
        pipeline_value = conn.execute(
            "SELECT COALESCE(SUM(COALESCE(deal_value, 0)), 0) FROM businesses WHERE COALESCE(outreach_status, 'New') NOT IN ('Lost', 'Won')"
        ).fetchone()[0]
        won_value = conn.execute(
            "SELECT COALESCE(SUM(COALESCE(deal_value, 0)), 0) FROM businesses WHERE outreach_status = 'Won'"
        ).fetchone()[0]
        closed_total = conn.execute(
            "SELECT COUNT(*) FROM businesses WHERE outreach_status IN ('Won', 'Lost')"
        ).fetchone()[0]
        won_count = conn.execute(
            "SELECT COUNT(*) FROM businesses WHERE outreach_status = 'Won'"
        ).fetchone()[0]
        win_rate = round((won_count / closed_total) * 100) if closed_total else 0
        avg_job_fit = conn.execute(
            "SELECT COALESCE(ROUND(AVG(fit)), 0) FROM oa_leads WHERE fit IS NOT NULL"
        ).fetchone()[0]
        followups_due = conn.execute(
            "SELECT COUNT(*) FROM followups WHERE status = 'pending'"
        ).fetchone()[0]
        groq_classified_social = conn.execute(
            "SELECT COUNT(*) FROM social_posts WHERE COALESCE(ai_classified, 0) = 1"
        ).fetchone()[0]
        p1_clients = [
            dict(r)
            for r in conn.execute(
                """SELECT id, name, outreach_status, COALESCE(deal_value, 0) AS deal_value,
                          COALESCE(priority, 'P2') AS priority, COALESCE(next_action, '') AS next_action
                   FROM businesses
                   WHERE COALESCE(outreach_status, 'New') NOT IN ('Won', 'Lost')
                   ORDER BY (COALESCE(priority, 'P2') = 'P1') DESC, COALESCE(deal_value, 0) DESC, updated_at DESC
                   LIMIT 5"""
            ).fetchall()
        ]
        top_jobs = [
            dict(r)
            for r in conn.execute(
                """SELECT id, company, role, source, status, fit, cv, contact_email, source_link
                   FROM oa_leads
                   WHERE source NOT IN ('show_hn', 'yc_launches', 'funding_news', 'product_hunt')
                   ORDER BY COALESCE(fit, -1) DESC, created_at DESC
                   LIMIT 6"""
            ).fetchall()
        ]
        recent_clients = [
            dict(r)
            for r in conn.execute(
                """SELECT id, name, website, location, source, outreach_status, COALESCE(lead_score, opportunity_score, 0) AS score
                   FROM businesses
                   ORDER BY updated_at DESC
                   LIMIT 6"""
            ).fetchall()
        ]
        recent_social = [
            dict(r)
            for r in conn.execute(
                """SELECT id, platform, community, title, intent_score, intent_label, status, url
                   FROM social_posts
                   ORDER BY intent_score DESC, created_at DESC
                   LIMIT 5"""
            ).fetchall()
        ]

    return {
        "workspace_mode": settings.get("workspace_mode", "solo"),
        "workspace_name": settings.get("workspace_name", "Cognivelle Studio"),
        "kpis": {
            "clients_total": biz_total,
            "jobs_total": job_total,
            "jobs_qualified": job_qualified,
            "jobs_no_email": job_no_email,
            "jobs_personal": jobs_personal,
            "jobs_cognivelle": jobs_cognivelle,
            "startups_total": startup_total,
            "social_posts": social_total,
            "social_high_intent": social_high,
            "pending_approvals": pending_job_emails + pending_client_emails + pending_wa,
            "pending_job_emails": pending_job_emails,
            "pending_client_emails": pending_client_emails,
            "pending_wa": pending_wa,
            "sent_today": sent_today,
            "daily_cap": int(settings.get("daily_send_cap", 15)),
            "active_team_members": team_count,
            "pipeline_value": pipeline_value,
            "won_value": won_value,
            "win_rate": win_rate,
            "avg_job_fit": int(avg_job_fit or 0),
            "followups_due": followups_due,
            "groq_classified_social": groq_classified_social,
        },
        "client_funnel": biz_stages,
        "p1_clients": p1_clients,
        "top_jobs": top_jobs,
        "recent_clients": recent_clients,
        "recent_social": recent_social,
        "env_readiness": get_env_readiness(),
    }
