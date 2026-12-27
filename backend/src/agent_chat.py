"""Lightweight AI research assistant backed by Groq + live DB context."""

from __future__ import annotations

import os
from typing import Any

from dotenv import dotenv_values
from groq import Groq

from .db import REPO_DIR, get_conn


def _find_groq_key() -> str | None:
    for var in ("GROQ_API_KEY_1", "GROQ_API_KEY_2", "GROQ_API_KEY_3", "GROQ_API_KEY", "GROQ_KEY_1", "GROQ_KEY_2", "GROQ_KEY_3"):
        val = os.getenv(var, "").strip()
        if val:
            return val
    for env_file in (REPO_DIR / "agent" / ".env", REPO_DIR / ".env"):
        if env_file.exists():
            vals = dotenv_values(env_file)
            for var in ("GROQ_API_KEY_1", "GROQ_API_KEY_2", "GROQ_API_KEY_3", "GROQ_API_KEY", "GROQ_KEY_1", "GROQ_KEY_2", "GROQ_KEY_3"):
                val = (vals.get(var) or "").strip()
                if val:
                    return val
    return None


def _build_context_snapshot() -> str:
    with get_conn() as conn:
        clients = conn.execute("SELECT COUNT(*) FROM businesses").fetchone()[0]
        jobs = conn.execute("SELECT COUNT(*) FROM oa_leads").fetchone()[0]
        qualified = conn.execute("SELECT COUNT(*) FROM oa_leads WHERE status = 'Qualified'").fetchone()[0]
        social = conn.execute("SELECT COUNT(*) FROM social_posts WHERE status = 'new'").fetchone()[0]
        pending_emails = conn.execute("SELECT COUNT(*) FROM oa_emails WHERE status = 'Pending review'").fetchone()[0]
        top_jobs = [
            f"- {r['company']} | {r['role']} (fit {r['fit']}, cv {r['cv']}, {r['status']})"
            for r in conn.execute(
                "SELECT company, role, fit, cv, status FROM oa_leads WHERE status = 'Qualified' ORDER BY fit DESC LIMIT 5"
            ).fetchall()
        ]
    lines = [
        f"Workspace stats: {clients} clients in CRM, {jobs} job/startup leads ({qualified} qualified), {social} new social posts, {pending_emails} drafts pending review.",
    ]
    if top_jobs:
        lines.append("Top qualified jobs:\n" + "\n".join(top_jobs))
    return "\n".join(lines)


def chat_with_assistant(messages: list[dict[str, str]]) -> dict[str, Any]:
    api_key = _find_groq_key()
    ctx = _build_context_snapshot()
    if not api_key:
        return {
            "reply": (
                "Groq API key is not configured yet in `agent/.env` or `.env` "
                "(set `GROQ_API_KEY_1` or `GROQ_KEY_1` to enable live AI replies).\n\n"
                f"Here is your current live workspace snapshot:\n{ctx}"
            ),
            "live": False,
        }

    system = (
        "You are Cognivelle's concise, tactical assistant helping the operator hunt "
        "both remote engineering jobs and freelance/agency clients via Reddit, Facebook, "
        "and cold outreach. Use the live workspace stats below when relevant.\n\n"
        f"{ctx}"
    )
    payload_msgs = [{"role": "system", "content": system}]
    for m in messages[-10:]:
        role = m.get("role")
        if role in ("user", "assistant"):
            payload_msgs.append({"role": role, "content": str(m.get("content") or "")})

    client = Groq(api_key=api_key)
    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=payload_msgs,
            temperature=0.3,
            max_tokens=700,
        )
        return {
            "reply": resp.choices[0].message.content or "",
            "live": True,
            "model": model,
        }
    except Exception as exc:
        return {
            "reply": f"Unable to reach Groq right now: {exc}",
            "live": False,
        }
