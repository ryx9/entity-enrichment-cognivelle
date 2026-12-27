"""Workspace settings, Solo/Team mode, CV profiles, and search presets."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .db import REPO_DIR, get_setting, set_setting

CVS_DIR = REPO_DIR / "cvs"

DEFAULT_WORKSPACE_SETTINGS: dict[str, Any] = {
    "workspace_mode": "solo",  # "solo" | "team"
    "workspace_name": "Cognivelle Studio",
    "operator_name": "Rizwan Abdullah",
    "operator_email": "",
    "operator_role": "Founder / AI & Full-Stack Engineer",
    "auto_assign_team": True,
    "candidate_country": "PK",
    "target_early_career": True,
    "fit_threshold": 58,
    "daily_send_cap": 15,
    "auto_send_enabled": False,
    "follow_up_delay_days": 6,
    "dedupe_window_days": 60,
    "enabled_sources": [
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
    ],
    "ats_company_slugs": {
        "greenhouse": [],
        "lever": [],
        "ashby": [],
    },
    "role_keywords": {
        "ai_ml": [
            "machine learning",
            "artificial intelligence",
            "data science",
            "llm",
            "ml engineer",
            "ai engineer",
            "data scientist",
            "nlp",
            "computer vision",
            "mlops",
            "agentic",
            "pytorch",
            "model training",
            "inference",
            "rag",
            "langchain",
            "langgraph",
        ],
        "web": [
            "frontend",
            "front end",
            "backend",
            "back end",
            "full stack",
            "fullstack",
            "web developer",
            "web engineer",
            "software engineer",
            "react",
            "typescript",
            "next.js",
            "nextjs",
            "django",
            "fastapi",
            "node.js",
            "rest api",
            "tailwind",
        ],
        "general": ["automation", "python", "developer", "engineer"],
    },
    "reddit_subreddits": [
        "forhire",
        "hiring",
        "slavelabour",
        "remotejs",
        "remotepython",
        "SaaS",
        "Entrepreneur",
        "startups",
        "freelance_forhire",
        "AI_Agents",
    ],
    "reddit_rss_base_url": "",
    "reddit_keywords": [
        "hiring",
        "looking for",
        "need a developer",
        "build a website",
        "ai engineer",
        "automation",
        "full stack",
        "remote",
        "react",
        "fastapi",
        "python",
        "freelance",
    ],
    "facebook_queries": [
        'site:facebook.com/groups "looking for a developer" OR "need a website"',
        'site:facebook.com/groups "hiring" ("remote" OR "AI" OR "full stack")',
        'site:facebook.com "need automation" OR "build an app"',
    ],
}


def get_workspace_settings() -> dict[str, Any]:
    stored = get_setting("workspace_settings", {})
    merged = {**DEFAULT_WORKSPACE_SETTINGS}
    if isinstance(stored, dict):
        merged.update(stored)
    return merged


def update_workspace_settings(patch: dict[str, Any]) -> dict[str, Any]:
    current = get_workspace_settings()
    allowed = set(DEFAULT_WORKSPACE_SETTINGS.keys())
    for k, v in patch.items():
        if k in allowed:
            if k == "workspace_mode" and v not in ("solo", "team"):
                raise ValueError("workspace_mode must be 'solo' or 'team'")
            if k == "fit_threshold":
                v = max(0, min(100, int(v)))
            if k == "daily_send_cap":
                v = max(1, min(500, int(v)))
            current[k] = v
    set_setting("workspace_settings", current)
    return current


def list_cv_profiles() -> list[dict[str, Any]]:
    CVS_DIR.mkdir(parents=True, exist_ok=True)
    profiles: list[dict[str, Any]] = []
    for role_type in ("ai_ml", "web", "general"):
        yaml_path = CVS_DIR / f"{role_type}.profile.yaml"
        pdf_path = CVS_DIR / f"{role_type}.pdf"
        raw_yaml = ""
        parsed: dict[str, Any] = {
            "role_type": role_type,
            "name": "",
            "summary": "",
            "skills": [],
            "projects": [],
            "links": [],
        }
        if yaml_path.exists():
            raw_yaml = yaml_path.read_text(encoding="utf-8")
            try:
                loaded = yaml.safe_load(raw_yaml)
                if isinstance(loaded, dict):
                    parsed.update(loaded)
            except yaml.YAMLError:
                pass
        profiles.append(
            {
                "role_type": role_type,
                "yaml_path": str(yaml_path),
                "pdf_exists": pdf_path.exists(),
                "pdf_path": str(pdf_path) if pdf_path.exists() else None,
                "raw_yaml": raw_yaml,
                "profile": parsed,
            }
        )
    return profiles


def save_cv_profile(role_type: str, data: dict[str, Any]) -> dict[str, Any]:
    if role_type not in ("ai_ml", "web", "general"):
        raise ValueError("role_type must be ai_ml, web, or general")
    CVS_DIR.mkdir(parents=True, exist_ok=True)
    yaml_path = CVS_DIR / f"{role_type}.profile.yaml"
    if "raw_yaml" in data and isinstance(data["raw_yaml"], str):
        loaded = yaml.safe_load(data["raw_yaml"])
        if not isinstance(loaded, dict):
            raise ValueError("YAML must be a mapping")
        yaml_path.write_text(data["raw_yaml"], encoding="utf-8")
    else:
        payload = {
            "role_type": role_type,
            "name": str(data.get("name", "")).strip(),
            "summary": str(data.get("summary", "")).strip(),
            "skills": list(data.get("skills", [])),
            "projects": list(data.get("projects", [])),
            "links": list(data.get("links", [])),
        }
        yaml_path.write_text(
            yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
    for prof in list_cv_profiles():
        if prof["role_type"] == role_type:
            return prof
    raise RuntimeError("Failed to reload saved CV profile")


def save_cv_pdf(role_type: str, content: bytes) -> dict[str, Any]:
    if role_type not in ("ai_ml", "web", "general"):
        raise ValueError("role_type must be ai_ml, web, or general")
    if not content.startswith(b"%PDF"):
        raise ValueError("Uploaded file must be a valid PDF")
    CVS_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = CVS_DIR / f"{role_type}.pdf"
    pdf_path.write_bytes(content)
    return {"role_type": role_type, "pdf_path": str(pdf_path), "size_bytes": len(content)}


def get_cv_pdf_path(role_type: str) -> Path:
    if role_type not in ("ai_ml", "web", "general"):
        raise ValueError("role_type must be ai_ml, web, or general")
    pdf_path = CVS_DIR / f"{role_type}.pdf"
    if not pdf_path.exists():
        raise FileNotFoundError(f"No PDF uploaded for {role_type}")
    return pdf_path
