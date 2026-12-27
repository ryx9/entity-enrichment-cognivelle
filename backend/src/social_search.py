"""Live Reddit & Facebook search + unified social ingestion.

- Reddit: uses public RSS/JSON feeds (conservative single-request fetch with
  clean User-Agent, keyword scoring, and zero login required).
- Facebook: routes queries through configured search router (EXA/FIRECRAWL/TAVILY)
  if available, AND supports instant batch paste/import of Facebook group posts.
- Routes any selected post directly into Client CRM (``businesses``) or
  Remote Jobs (``oa_leads``) in one click.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import feedparser
import httpx
from bs4 import BeautifulSoup

from .crm import create_business
from .db import MCP_DIR, get_conn, now_iso
from .jobs import create_manual_job_lead
from .settings import get_workspace_settings

_USER_AGENT = "CognivelleCommandCenter/1.0 (personal lead & job research)"
_OAUTH_TOKEN_CACHE: dict[str, Any] = {"token": None, "expires_at": 0.0}


def _get_reddit_oauth_token() -> tuple[str, str]:
    """Obtain and cache a Bearer token for https://oauth.reddit.com.

    Supports both client_credentials (app-only: REDDIT_CLIENT_ID +
    REDDIT_CLIENT_SECRET) and script/password grant (+ REDDIT_USERNAME +
    REDDIT_PASSWORD).
    """
    from .delivery import _env_lookup

    client_id = _env_lookup("REDDIT_CLIENT_ID")
    client_secret = _env_lookup("REDDIT_CLIENT_SECRET")
    username = _env_lookup("REDDIT_USERNAME")
    password = _env_lookup("REDDIT_PASSWORD")
    user_agent = _env_lookup("REDDIT_USER_AGENT") or (
        f"linux:cognivelle-command-center:v1.0 (by /u/{username})"
        if username
        else "linux:cognivelle-command-center:v1.0"
    )
    if not client_id or not client_secret:
        raise RuntimeError("REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET are not configured.")

    now = time.time()
    if _OAUTH_TOKEN_CACHE["token"] and now < _OAUTH_TOKEN_CACHE["expires_at"] - 60:
        return str(_OAUTH_TOKEN_CACHE["token"]), user_agent

    if username and password:
        data = {"grant_type": "password", "username": username, "password": password}
    else:
        data = {"grant_type": "client_credentials"}

    with httpx.Client(timeout=12.0, headers={"User-Agent": user_agent}) as client:
        resp = client.post(
            "https://www.reddit.com/api/v1/access_token",
            auth=(client_id, client_secret),
            data=data,
        )
        resp.raise_for_status()
        payload = resp.json()

    token = payload.get("access_token")
    if not token:
        raise RuntimeError(f"Reddit OAuth token response missing access_token: {payload}")
    expires_in = int(payload.get("expires_in") or 3600)
    _OAUTH_TOKEN_CACHE["token"] = token
    _OAUTH_TOKEN_CACHE["expires_at"] = now + expires_in
    return str(token), user_agent


def _search_reddit_oauth(
    subs: list[str],
    kws: list[str],
    query: str,
    sort: str,
    limit: int,
) -> list[dict[str, Any]]:
    """Fetch Reddit posts directly from https://oauth.reddit.com/r/<subs>/..."""
    token, user_agent = _get_reddit_oauth_token()
    joined = "+".join(subs)
    safe_sort = sort if sort in ("new", "hot", "top", "rising", "relevance") else "new"
    headers = {"Authorization": f"bearer {token}", "User-Agent": user_agent}

    if query.strip():
        url = f"https://oauth.reddit.com/r/{joined}/search"
        params: dict[str, Any] = {
            "q": query.strip(),
            "restrict_sr": "on",
            "sort": safe_sort,
            "t": "week",
            "limit": min(limit, 50),
            "raw_json": 1,
        }
    else:
        endpoint_sort = safe_sort if safe_sort in ("new", "hot", "top", "rising") else "new"
        url = f"https://oauth.reddit.com/r/{joined}/{endpoint_sort}"
        params = {"limit": min(limit, 50), "raw_json": 1}

    with httpx.Client(headers=headers, timeout=12.0, follow_redirects=True) as client:
        resp = client.get(url, params=params)
        if resp.status_code == 401:
            _OAUTH_TOKEN_CACHE["token"] = None
            _OAUTH_TOKEN_CACHE["expires_at"] = 0.0
        if resp.status_code == 429:
            raise RuntimeError("Reddit OAuth rate limit reached (429). Wait and retry.")
        resp.raise_for_status()
        children = ((resp.json() or {}).get("data") or {}).get("children") or []

    items: list[dict[str, Any]] = []
    for child in children[:limit]:
        data = child.get("data") if isinstance(child, dict) else None
        if not isinstance(data, dict):
            continue
        title = str(data.get("title") or "").strip()
        body = str(data.get("selftext") or "").strip()[:2000]
        permalink = str(data.get("permalink") or "")
        link = f"https://www.reddit.com{permalink}" if permalink.startswith("/") else str(data.get("url") or "")
        author = str(data.get("author") or "")
        community = str(data.get("subreddit_name_prefixed") or f"r/{data.get('subreddit') or subs[0]}")
        created_utc = data.get("created_utc")
        published_at = (
            datetime.fromtimestamp(float(created_utc), tz=UTC).isoformat()
            if created_utc
            else now_iso()
        )
        score, label, matched = _score_social_intent(f"{title} {body}", kws)
        post_id = "rd_" + hashlib.sha256((str(data.get("id") or link or title)).encode("utf-8")).hexdigest()[:16]
        items.append(
            {
                "id": post_id,
                "platform": "reddit",
                "community": community,
                "title": title,
                "body": body,
                "author": author,
                "url": link,
                "matched_keywords": matched,
                "intent_score": score,
                "intent_label": label,
                "status": "new",
                "published_at": published_at,
            }
        )
    return items


def _clean_html(raw: str) -> str:
    if not raw:
        return ""
    soup = BeautifulSoup(raw, "html.parser")
    text = soup.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()[:2000]


def _score_social_intent(text: str, keywords: list[str]) -> tuple[int, str, list[str]]:
    lower = text.lower()
    matched = [kw for kw in keywords if kw.lower() in lower]
    score = 20 + len(matched) * 14
    if any(p in lower for p in ("[hiring]", "hiring", "looking to hire", "paid", "budget", "$", "usd", "/hr")):
        score += 22
    if any(p in lower for p in ("need a developer", "looking for a dev", "build a website", "need automation", "freelance")):
        score += 18
    if any(p in lower for p in ("[for hire]", "i am available", "seeking work", "hire me")):
        score -= 35
    score = max(0, min(100, score))
    if score >= 65:
        label = "high_intent"
    elif score >= 40:
        label = "potential"
    else:
        label = "low"
    return score, label, matched[:8]


def _classify_with_groq(item: dict[str, Any]) -> dict[str, Any]:
    """Post-filter Groq BD classifier for Reddit & Facebook leads.

    Runs only on posts that pass the initial keyword/heuristic filter so token
    budget is protected. Falls back cleanly to heuristic values if no Groq key
    is configured or if the API errors.
    """
    from .agent_chat import _find_groq_key

    api_key = _find_groq_key()
    if not api_key:
        return {
            "ai_classified": 0,
            "ai_track": "",
            "ai_reason": "Groq key not configured — scored by keyword filter",
            "ai_suggested_pitch": "",
            "classified_by": "heuristic",
        }

    try:
        import os
        from groq import Groq

        client = Groq(api_key=api_key)
        model = os.getenv("GROQ_CLASSIFIER_MODEL") or os.getenv("GROQ_MODEL") or "openai/gpt-oss-20b"
        prompt = (
            "You are an enterprise Business Development (BD) lead qualifier for a solo AI & full-stack engineer.\n"
            "Classify this social media post that passed initial keyword filtering.\n"
            f"Platform: {item.get('platform')}\n"
            f"Community: {item.get('community')}\n"
            f"Title: {item.get('title', '')[:300]}\n"
            f"Body: {item.get('body', '')[:900]}\n\n"
            "Return strict JSON with keys:\n"
            "- is_lead: boolean (true if real paying client opportunity or real remote hiring post; false for self-promo/[FOR HIRE]/noise)\n"
            "- track: 'client' | 'job' | 'skip'\n"
            "- intent_score: integer 0-100\n"
            "- intent_label: 'high_intent' | 'potential' | 'low' | 'skip'\n"
            "- reason: concise 1-sentence BD rationale (max 140 chars)\n"
            "- suggested_pitch: tailored 1-2 sentence DM/email opener if is_lead else empty string"
        )
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            max_tokens=320,
            response_format={"type": "json_object"},
        )
        data = json.loads(resp.choices[0].message.content or "{}")
        is_lead = bool(data.get("is_lead", False))
        track = str(data.get("track") or ("skip" if not is_lead else "client")).lower()
        if track not in ("client", "job", "skip"):
            track = "skip" if not is_lead else "client"
        ai_score = max(0, min(100, int(data.get("intent_score", item.get("intent_score", 0)))))
        ai_label = str(data.get("intent_label") or ("high_intent" if ai_score >= 70 else "potential" if ai_score >= 45 else "low")).lower()
        if not is_lead or track == "skip":
            ai_label = "low"
            ai_score = min(ai_score, 35)
        return {
            "ai_classified": 1,
            "ai_track": track,
            "ai_reason": str(data.get("reason") or "")[:240],
            "ai_suggested_pitch": str(data.get("suggested_pitch") or "")[:500],
            "classified_by": "groq",
            "intent_score": ai_score,
            "intent_label": ai_label,
        }
    except Exception as exc:
        return {
            "ai_classified": 0,
            "ai_track": "",
            "ai_reason": f"Groq unavailable ({str(exc)[:80]}) — heuristic score kept",
            "ai_suggested_pitch": "",
            "classified_by": "heuristic",
        }


def _apply_ai_classification(item: dict[str, Any], *, min_heuristic_score: int = 30) -> dict[str, Any]:
    if int(item.get("intent_score", 0)) < min_heuristic_score:
        item.setdefault("ai_classified", 0)
        item.setdefault("ai_track", "skip")
        item.setdefault("ai_reason", "Filtered out before Groq (low keyword score)")
        item.setdefault("ai_suggested_pitch", "")
        item.setdefault("classified_by", "heuristic")
        return item
    ai = _classify_with_groq(item)
    item.update(ai)
    return item


def classify_stored_social_post(post_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM social_posts WHERE id = ?", (post_id,)).fetchone()
    if not row:
        raise KeyError("Social post not found")
    item = dict(row)
    ai = _classify_with_groq(item)
    new_score = ai.get("intent_score", item["intent_score"])
    new_label = ai.get("intent_label", item["intent_label"])
    with get_conn() as conn:
        conn.execute(
            """UPDATE social_posts
               SET intent_score = ?, intent_label = ?, ai_classified = ?, ai_track = ?,
                   ai_reason = ?, ai_suggested_pitch = ?, classified_by = ?
               WHERE id = ?""",
            (
                new_score,
                new_label,
                ai["ai_classified"],
                ai["ai_track"],
                ai["ai_reason"],
                ai["ai_suggested_pitch"],
                ai["classified_by"],
                post_id,
            ),
        )
        updated = dict(conn.execute("SELECT * FROM social_posts WHERE id = ?", (post_id,)).fetchone())
    try:
        updated["matched_keywords"] = json.loads(updated["matched_keywords"])
    except json.JSONDecodeError:
        updated["matched_keywords"] = []
    return updated


def classify_pending_social_posts(limit: int = 12) -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id FROM social_posts
               WHERE status = 'new' AND COALESCE(ai_classified, 0) = 0 AND intent_score >= 30
               ORDER BY intent_score DESC, created_at DESC
               LIMIT ?""",
            (max(1, min(30, limit)),),
        ).fetchall()
    groq_done = 0
    fallback = 0
    for r in rows:
        updated = classify_stored_social_post(r["id"])
        if updated.get("classified_by") == "groq":
            groq_done += 1
        else:
            fallback += 1
    return {"processed": len(rows), "groq_classified": groq_done, "heuristic_fallback": fallback}


def _search_web_direct(
    query: str,
    max_results: int = 10,
    include_domains: list[str] | None = None,
) -> list[dict[str, str]]:
    """Lightweight HTTP search using Exa, Tavily, or Firecrawl directly (no crawlee dependency)."""
    from .delivery import _env_lookup

    exa_key = _env_lookup("EXA_API_KEY")
    if exa_key:
        try:
            body: dict[str, Any] = {
                "query": query,
                "numResults": max_results,
                "contents": {"text": {"maxCharacters": 800}},
            }
            if include_domains:
                body["includeDomains"] = include_domains
            with httpx.Client(timeout=15.0) as client:
                r = client.post(
                    "https://api.exa.ai/search",
                    headers={"x-api-key": exa_key, "Content-Type": "application/json"},
                    json=body,
                )
                r.raise_for_status()
                results = r.json().get("results") or []
                if results:
                    return [
                        {
                            "title": str(it.get("title") or ""),
                            "url": str(it.get("url") or ""),
                            "snippet": str(it.get("text") or ""),
                            "author": str(it.get("author") or ""),
                        }
                        for it in results
                    ]
        except Exception:
            pass

    tavily_key = _env_lookup("TAVILY_API_KEY")
    if tavily_key:
        try:
            body = {
                "api_key": tavily_key,
                "query": query,
                "max_results": max_results,
                "search_depth": "basic",
            }
            if include_domains:
                body["include_domains"] = include_domains
            with httpx.Client(timeout=15.0) as client:
                r = client.post("https://api.tavily.com/search", json=body)
                r.raise_for_status()
                results = r.json().get("results") or []
                if results:
                    return [
                        {
                            "title": str(it.get("title") or ""),
                            "url": str(it.get("url") or ""),
                            "snippet": str(it.get("content") or ""),
                            "author": "",
                        }
                        for it in results
                    ]
        except Exception:
            pass

    firecrawl_key = _env_lookup("FIRECRAWL_API_KEY")
    if firecrawl_key:
        with httpx.Client(timeout=15.0) as client:
            r = client.post(
                "https://api.firecrawl.dev/v1/search",
                headers={"Authorization": f"Bearer {firecrawl_key}", "Content-Type": "application/json"},
                json={"query": query, "limit": max_results},
            )
            r.raise_for_status()
            results = r.json().get("data") or []
            return [
                {
                    "title": str(it.get("title") or ""),
                    "url": str(it.get("url") or ""),
                    "snippet": str(it.get("description") or ""),
                    "author": "",
                }
                for it in results
            ]

    raise RuntimeError("No search API key configured (EXA_API_KEY, TAVILY_API_KEY, or FIRECRAWL_API_KEY).")


def _search_reddit_via_router(subs: list[str], kws: list[str], query: str, limit: int) -> list[dict[str, Any]]:
    """Fallback using configured EXA/TAVILY/FIRECRAWL HTTP APIs when RSS is blocked/unavailable."""
    sub_clause = " OR ".join(f"site:reddit.com/r/{s}" for s in subs[:5])
    q_text = query.strip() or 'hiring OR "looking for" OR "need a developer"'
    full_q = f"({sub_clause}) ({q_text})"
    raw = _search_web_direct(full_q, max_results=min(limit, 15))
    items: list[dict[str, Any]] = []
    for r in raw or []:
        title = str(r.get("title") or "Reddit post").strip()
        url = str(r.get("url") or r.get("link") or "").strip()
        body = str(r.get("snippet") or r.get("content") or title).strip()[:2000]
        sub_match = re.search(r"/r/([^/]+)/", url, re.I)
        community = f"r/{sub_match.group(1)}" if sub_match else f"r/{subs[0]}"
        score, label, matched = _score_social_intent(f"{title} {body}", kws)
        post_id = "rd_" + hashlib.sha256((url or title).encode("utf-8")).hexdigest()[:16]
        items.append(
            {
                "id": post_id,
                "platform": "reddit",
                "community": community,
                "title": title,
                "body": body,
                "author": "",
                "url": url,
                "matched_keywords": matched,
                "intent_score": score,
                "intent_label": label,
                "status": "new",
                "published_at": now_iso(),
            }
        )
    return items


def _search_reddit_via_rdt_cli(
    subs: list[str],
    kws: list[str],
    query: str,
    limit: int,
) -> list[dict[str, Any]]:
    """Fetch Reddit posts via Agent-Reach's rdt-cli backend (no Reddit OAuth app required)."""
    rdt_bin = shutil.which("rdt")
    if not rdt_bin:
        raise RuntimeError("rdt CLI (Agent-Reach Reddit backend) is not installed on PATH.")

    raw_posts: list[dict[str, Any]] = []
    errors: list[str] = []
    per_sub = max(3, min(limit, 15))
    if query.strip():
        for sub in subs[:5]:
            cmd = [
                rdt_bin, "search", query.strip(),
                "-r", sub, "-s", "new", "-t", "week",
                "-n", str(per_sub), "--json", "--full-text",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
            if proc.stdout.strip():
                rows, err = _parse_rdt_json(proc.stdout, default_sub=sub)
                if err:
                    errors.append(f"r/{sub}: {err}")
                else:
                    raw_posts.extend(rows)
    else:
        for sub in subs[:5]:
            cmd = [
                rdt_bin, "sub", sub, "-s", "new",
                "-n", str(per_sub), "--json", "--full-text",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
            if proc.stdout.strip():
                rows, err = _parse_rdt_json(proc.stdout, default_sub=sub)
                if err:
                    errors.append(f"r/{sub}: {err}")
                else:
                    raw_posts.extend(rows)

    if not raw_posts and errors:
        raise RuntimeError("; ".join(errors[:2]) + " (run `rdt login` to authenticate)")

    items: list[dict[str, Any]] = []
    for data in raw_posts[:limit]:
        title = str(data.get("title") or "").strip()
        if not title:
            continue
        body = str(data.get("selftext") or data.get("body") or data.get("text") or "").strip()[:2000]
        permalink = str(data.get("permalink") or "")
        link = (
            f"https://www.reddit.com{permalink}"
            if permalink.startswith("/")
            else str(data.get("url") or "")
        )
        author = str(data.get("author") or "")
        sub_val = str(data.get("subreddit") or data.get("subreddit_name_prefixed") or subs[0])
        community = sub_val if sub_val.startswith("r/") else f"r/{sub_val}"
        score, label, matched = _score_social_intent(f"{title} {body}", kws)
        post_id = "rd_" + hashlib.sha256(str(data.get("id") or link or title).encode("utf-8")).hexdigest()[:16]
        created = data.get("created_utc")
        published_at = (
            datetime.fromtimestamp(float(created), tz=UTC).isoformat()
            if isinstance(created, (int, float))
            else str(data.get("published_at") or now_iso())
        )
        items.append(
            {
                "id": post_id,
                "platform": "reddit",
                "community": community,
                "title": title,
                "body": body,
                "author": author,
                "url": link,
                "matched_keywords": matched,
                "intent_score": score,
                "intent_label": label,
                "status": "new",
                "published_at": published_at,
            }
        )
    return items


def _parse_rdt_json(stdout: str, default_sub: str = "") -> tuple[list[dict[str, Any]], str | None]:
    """Parse rdt-cli JSON output (including schema_version=1 envelope)."""
    try:
        parsed = json.loads(stdout)
    except json.JSONDecodeError:
        return [], "invalid JSON from rdt"

    if isinstance(parsed, dict) and parsed.get("ok") is False:
        err = parsed.get("error") or {}
        msg = err.get("message") if isinstance(err, dict) else str(err)
        return [], str(msg or "rdt returned ok=false")

    # Unwrap schema_version=1 {"ok": true, "data": ...}
    if isinstance(parsed, dict) and parsed.get("ok") is True and "data" in parsed:
        parsed = parsed["data"]

    if isinstance(parsed, list):
        rows = [r for r in parsed if isinstance(r, dict)]
    elif isinstance(parsed, dict):
        if isinstance(parsed.get("posts"), list):
            rows = parsed["posts"]
        elif isinstance(parsed.get("items"), list):
            rows = parsed["items"]
        elif isinstance(parsed.get("results"), list):
            rows = parsed["results"]
        elif isinstance((parsed.get("data") or {}).get("children"), list):
            rows = [
                c.get("data")
                for c in parsed["data"]["children"]
                if isinstance(c, dict) and isinstance(c.get("data"), dict)
            ]
        else:
            rows = []
    else:
        rows = []

    if default_sub:
        for r in rows:
            r.setdefault("subreddit", default_sub)
    return rows, None


def search_reddit_live(
    subreddits: list[str] | None = None,
    keywords: list[str] | None = None,
    query: str = "",
    sort: str = "new",
    limit: int = 25,
    save: bool = True,
) -> dict[str, Any]:
    settings = get_workspace_settings()
    subs = [
        re.sub(r"^/?r/", "", s.strip(), flags=re.I)
        for s in (subreddits or settings.get("reddit_subreddits", ["forhire", "remotejs"]))
        if s.strip()
    ][:10]
    subs = [s for s in subs if s]
    kws = [k.strip() for k in (keywords or settings.get("reddit_keywords", ["hiring", "developer"])) if k.strip()]
    if not subs:
        return {"items": [], "error": "Provide at least one subreddit"}

    joined = "+".join(subs)
    from .delivery import _env_lookup
    base_url = (
        str(settings.get("reddit_rss_base_url") or "").strip()
        or _env_lookup("REDDIT_RSS_BASE_URL")
        or "https://www.reddit.com"
    ).rstrip("/")

    if query.strip():
        url = f"{base_url}/r/{joined}/search.rss"
        params = {"q": query.strip(), "restrict_sr": "on", "sort": sort, "t": "week"}
    else:
        url = f"{base_url}/r/{joined}/{sort}/.rss"
        params = {}

    items: list[dict[str, Any]] = []
    error: str | None = None
    via = "agent_reach_rdt"

    # 1. Primary: Agent-Reach / rdt-cli (zero Reddit OAuth app required when installed)
    if shutil.which("rdt"):
        try:
            items = _search_reddit_via_rdt_cli(subs, kws, query, limit)
            if items:
                via = "agent_reach_rdt"
        except Exception as exc:
            error = f"Agent-Reach (rdt) error: {exc}"

    # 2. Secondary: Official Reddit OAuth API (https://oauth.reddit.com/r/...)
    from .delivery import _env_lookup
    has_oauth = bool(_env_lookup("REDDIT_CLIENT_ID") and _env_lookup("REDDIT_CLIENT_SECRET"))
    if not items and has_oauth:
        try:
            items = _search_reddit_oauth(subs, kws, query, sort, limit)
            via = "oauth"
            error = None
        except Exception as exc:
            error = f"Reddit OAuth error: {exc}"

    # 2. Secondary: Self-hosted redditapis/reddit-rss (when REDDIT_RSS_BASE_URL is set)
    if not items and _env_lookup("REDDIT_RSS_BASE_URL"):
        try:
            with httpx.Client(headers={"User-Agent": _USER_AGENT}, timeout=12.0, follow_redirects=True) as client:
                resp = client.get(url, params=params)
                if resp.status_code in (429, 403, 404):
                    error = f"RSS returned {resp.status_code} from {base_url}"
                else:
                    resp.raise_for_status()
                    feed = feedparser.parse(resp.content)
                    for entry in feed.entries[:limit]:
                        title = _clean_html(getattr(entry, "title", ""))
                        body = _clean_html(getattr(entry, "summary", "") or getattr(entry, "description", ""))
                        link = str(getattr(entry, "link", "") or "")
                        author = str(getattr(entry, "author", "") or "").replace("/u/", "")
                        sub_match = re.search(r"/r/([^/]+)/", link, re.I)
                        community = f"r/{sub_match.group(1)}" if sub_match else f"r/{subs[0]}"
                        score, label, matched = _score_social_intent(f"{title} {body}", kws)
                        post_id = "rd_" + hashlib.sha256((link or title).encode("utf-8")).hexdigest()[:16]
                        published_at = str(getattr(entry, "published", "") or now_iso())
                        items.append(
                            {
                                "id": post_id,
                                "platform": "reddit",
                                "community": community,
                                "title": title,
                                "body": body,
                                "author": author,
                                "url": link,
                                "matched_keywords": matched,
                                "intent_score": score,
                                "intent_label": label,
                                "status": "new",
                                "published_at": published_at,
                            }
                        )
                    if items:
                        via = "rss"
                        error = None
        except Exception as exc:
            error = f"Reddit RSS error: {exc}"

    # 3. Fallback: direct Exa / Tavily / Firecrawl REST search when OAuth keys aren't set yet
    if not items:
        try:
            fallback_items = _search_reddit_via_router(subs, kws, query, limit)
            if fallback_items:
                items = fallback_items
                via = "search_router"
                error = None
        except Exception as fb_exc:
            prefix = f"{error}; " if error else ""
            error = f"{prefix}Set REDDIT_CLIENT_ID & REDDIT_CLIENT_SECRET in .env for oauth.reddit.com (fallback failed: {str(fb_exc)[:120]})."

    # Stage 2: run Groq classification on top filtered candidates (cap per fetch to protect rate limits)
    items.sort(key=lambda x: x["intent_score"], reverse=True)
    groq_count = 0
    for item in items:
        if groq_count >= 10:
            item.setdefault("classified_by", "heuristic")
            continue
        if item["intent_score"] >= 35:
            _apply_ai_classification(item, min_heuristic_score=35)
            if item.get("classified_by") == "groq":
                groq_count += 1

    if save and items:
        with get_conn() as conn:
            for item in items:
                conn.execute(
                    """INSERT OR IGNORE INTO social_posts
                       (id, platform, community, title, body, author, url, matched_keywords,
                        intent_score, intent_label, status, published_at, created_at,
                        ai_classified, ai_track, ai_reason, ai_suggested_pitch, classified_by)
                       VALUES (?, 'reddit', ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        item["id"],
                        item["community"],
                        item["title"],
                        item["body"],
                        item["author"],
                        item["url"],
                        json.dumps(item["matched_keywords"]),
                        item["intent_score"],
                        item["intent_label"],
                        item["published_at"],
                        now_iso(),
                        item.get("ai_classified", 0),
                        item.get("ai_track", ""),
                        item.get("ai_reason", ""),
                        item.get("ai_suggested_pitch", ""),
                        item.get("classified_by", "heuristic"),
                    ),
                )
    items.sort(key=lambda x: x["intent_score"], reverse=True)
    return {"items": items, "count": len(items), "groq_classified": groq_count, "via": via, "subreddits": subs, "error": error}


def search_facebook_live(
    query: str,
    keywords: list[str] | None = None,
    max_results: int = 10,
    save: bool = True,
) -> dict[str, Any]:
    """Search public Facebook posts/groups via the configured MCP search router."""
    settings = get_workspace_settings()
    kws = keywords or settings.get("reddit_keywords", ["hiring", "developer", "website"])
    fb_query = query.strip()
    if "facebook.com" not in fb_query.lower():
        fb_query = f"site:facebook.com/groups {fb_query}"

    try:
        raw_results = _search_web_direct(
            fb_query,
            max_results=max_results,
            include_domains=["facebook.com"],
        )
        raw_results = [r for r in raw_results if "facebook.com" in str(r.get("url") or "").lower()]
    except Exception as exc:
        return {
            "items": [],
            "error": (
                f"Live Facebook web search needs a search API key in .env or mcp/.env "
                f"(EXA_API_KEY, FIRECRAWL_API_KEY, or TAVILY_API_KEY). You can also "
                f"paste Facebook group posts below to analyze & ingest immediately. ({exc})"
            ),
        }

    items: list[dict[str, Any]] = []
    for r in raw_results or []:
        title = str(r.get("title") or "Facebook Post").strip()
        url = str(r.get("url") or r.get("link") or "").strip()
        body = str(r.get("snippet") or r.get("content") or title).strip()[:2000]
        score, label, matched = _score_social_intent(f"{title} {body}", kws)
        post_id = "fb_" + hashlib.sha256((url or title).encode("utf-8")).hexdigest()[:16]
        items.append(
            {
                "id": post_id,
                "platform": "facebook",
                "community": "Facebook Search",
                "title": title,
                "body": body,
                "author": str(r.get("author") or ""),
                "url": url,
                "matched_keywords": matched,
                "intent_score": score,
                "intent_label": label,
                "status": "new",
                "published_at": now_iso(),
            }
        )

    items.sort(key=lambda x: x["intent_score"], reverse=True)
    groq_count = 0
    for item in items[:10]:
        if item["intent_score"] >= 35:
            _apply_ai_classification(item, min_heuristic_score=35)
            if item.get("classified_by") == "groq":
                groq_count += 1

    if save and items:
        with get_conn() as conn:
            for item in items:
                conn.execute(
                    """INSERT OR IGNORE INTO social_posts
                       (id, platform, community, title, body, author, url, matched_keywords,
                        intent_score, intent_label, status, published_at, created_at,
                        ai_classified, ai_track, ai_reason, ai_suggested_pitch, classified_by)
                       VALUES (?, 'facebook', ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        item["id"],
                        item["community"],
                        item["title"],
                        item["body"],
                        item["author"],
                        item["url"],
                        json.dumps(item["matched_keywords"]),
                        item["intent_score"],
                        item["intent_label"],
                        item["published_at"],
                        now_iso(),
                        item.get("ai_classified", 0),
                        item.get("ai_track", ""),
                        item.get("ai_reason", ""),
                        item.get("ai_suggested_pitch", ""),
                        item.get("classified_by", "heuristic"),
                    ),
                )
    items.sort(key=lambda x: x["intent_score"], reverse=True)
    return {"items": items, "count": len(items), "groq_classified": groq_count, "query": fb_query, "error": None}


def import_social_post(payload: dict[str, Any]) -> dict[str, Any]:
    platform = str(payload.get("platform") or "facebook").lower()
    if platform not in ("reddit", "facebook"):
        raise ValueError("platform must be 'reddit' or 'facebook'")
    title = str(payload.get("title") or "").strip() or f"{platform.title()} post"
    body = str(payload.get("body") or "").strip()
    if not body and not title:
        raise ValueError("title or body is required")
    community = str(payload.get("community") or "").strip()
    author = str(payload.get("author") or "").strip()
    url = str(payload.get("url") or "").strip()
    settings = get_workspace_settings()
    score, label, matched = _score_social_intent(
        f"{title} {body}", settings.get("reddit_keywords", [])
    )
    post_id = f"{'rd' if platform == 'reddit' else 'fb'}_{uuid.uuid4().hex[:14]}"
    item: dict[str, Any] = {
        "id": post_id,
        "platform": platform,
        "community": community,
        "title": title,
        "body": body,
        "author": author,
        "url": url,
        "matched_keywords": matched,
        "intent_score": score,
        "intent_label": label,
        "status": "new",
    }
    _apply_ai_classification(item, min_heuristic_score=30)
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO social_posts
               (id, platform, community, title, body, author, url, matched_keywords,
                intent_score, intent_label, status, published_at, created_at,
                ai_classified, ai_track, ai_reason, ai_suggested_pitch, classified_by)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?, ?, ?, ?, ?, ?)""",
            (
                post_id,
                platform,
                community,
                title,
                body,
                author,
                url,
                json.dumps(matched),
                item["intent_score"],
                item["intent_label"],
                now_iso(),
                now_iso(),
                item.get("ai_classified", 0),
                item.get("ai_track", ""),
                item.get("ai_reason", ""),
                item.get("ai_suggested_pitch", ""),
                item.get("classified_by", "heuristic"),
            ),
        )
    return item


def list_social_posts(platform: str = "", status: str = "", search: str = "", limit: int = 100) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if platform:
        clauses.append("platform = ?")
        params.append(platform)
    if status:
        clauses.append("status = ?")
        params.append(status)
    if search:
        like = f"%{search}%"
        clauses.append("(title LIKE ? OR body LIKE ? OR community LIKE ?)")
        params.extend([like, like, like])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT * FROM social_posts {where} ORDER BY intent_score DESC, created_at DESC LIMIT ?",
            [*params, limit],
        ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        try:
            item["matched_keywords"] = json.loads(item["matched_keywords"])
        except json.JSONDecodeError:
            item["matched_keywords"] = []
        out.append(item)
    return out


def route_social_post(post_id: str, target: str) -> dict[str, Any]:
    """Send a social post straight into Client CRM or Remote Jobs."""
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM social_posts WHERE id = ?", (post_id,)).fetchone()
    if not row:
        raise KeyError("Social post not found")
    post = dict(row)

    if target == "client":
        biz = create_business(
            {
                "name": post["title"][:120],
                "source": post["platform"],
                "source_url": post["url"],
                "notes": f"Community: {post['community']}\nAuthor: {post['author']}\n\n{post['body']}",
                "opportunity_score": post["intent_score"],
                "lead_score": post["intent_score"],
                "outreach_status": "New",
            }
        )
        with get_conn() as conn:
            conn.execute(
                "UPDATE social_posts SET status = 'routed', routed_to = 'client' WHERE id = ?",
                (post_id,),
            )
        return {"routed_to": "client", "business": biz}
    if target == "job":
        job = create_manual_job_lead(
            {
                "company": post["community"] or post["author"] or f"{post['platform'].title()} Poster",
                "role": post["title"][:140],
                "source": post["platform"],
                "source_link": post["url"],
                "location": "Remote",
                "notes": post["body"],
            }
        )
        with get_conn() as conn:
            conn.execute(
                "UPDATE social_posts SET status = 'routed', routed_to = 'job' WHERE id = ?",
                (post_id,),
            )
        return {"routed_to": "job", "job": job}
    if target == "dismiss":
        with get_conn() as conn:
            conn.execute(
                "UPDATE social_posts SET status = 'dismissed', routed_to = 'dismiss' WHERE id = ?",
                (post_id,),
            )
        return {"routed_to": "dismiss"}
    raise ValueError("target must be 'client', 'job', or 'dismiss'")


def delete_social_post(post_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("DELETE FROM social_posts WHERE id = ?", (post_id,))
    return {"deleted": post_id}
