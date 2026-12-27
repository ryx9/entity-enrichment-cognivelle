"""Website contact extraction, explainable lead scoring, and Maps discovery."""

from __future__ import annotations

import json
import re
import sys
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from .crm import add_contact, get_business, update_business
from .db import REPO_DIR, get_conn, now_iso

if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

try:
    from mvp import scrapers_manager as _sm
except Exception:
    _sm = None

_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
_OBF_EMAIL_RE = re.compile(
    r"([a-zA-Z0-9._%+\-]+)\s*(?:\[at\]|\(at\)|\sat\s)\s*([a-zA-Z0-9.\-]+)\s*(?:\[dot\]|\(dot\)|\sdot\s)\s*([a-zA-Z]{2,})",
    re.I,
)
_PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-()]{7,18}\d)")
_IGNORED_EMAIL_EXT = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js", ".woff")
_IGNORED_EMAIL_DOMAINS = ("example.com", "sentry.io", "wixpress.com", "schema.org", "w3.org")

BOOKING_HINTS = ("calendly.com", "cal.com", "acuityscheduling", "book now", "schedule appointment", "booking")
WHATSAPP_HINTS = ("wa.me/", "api.whatsapp.com", "whatsapp")
HIGH_VALUE_NICHES = {
    "dental": "Website modernization + WhatsApp appointment automation",
    "clinic": "Patient booking site + automated WhatsApp reminders",
    "medical": "Modern website + intake & booking automation",
    "real estate": "Lead-capture landing pages + WhatsApp AI agent",
    "realtor": "Property showcase + instant WhatsApp inquiry routing",
    "salon": "Visual booking site + WhatsApp reminder flow",
    "spa": "Online booking experience + repeat-client reminders",
    "gym": "Membership funnel + automated trial follow-ups",
    "hotel": "Direct booking engine + WhatsApp concierge",
    "restaurant": "Digital menu + WhatsApp ordering/reservations",
    "legal": "Client intake automation + consultation scheduling",
    "law": "Consultation funnel + automated client intake",
    "agency": "High-converting portfolio + lead qualification pipeline",
    "ecommerce": "Storefront speed + abandoned-cart WhatsApp recovery",
    "school": "Operations portal + parent WhatsApp assistant",
}


def _normalize_url(raw: str) -> str:
    url = raw.strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def crawl_website_contacts(url: str) -> dict[str, Any]:
    target = _normalize_url(url)
    if not target:
        raise ValueError("URL is required")
    parsed = urlparse(target)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Provide a valid http/https URL")

    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; CognivelleCommandCenter/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    }
    with httpx.Client(headers=headers, timeout=12.0, follow_redirects=True) as client:
        resp = client.get(target)
        resp.raise_for_status()
        html = resp.text[:400_000]
        final_url = str(resp.url)

    soup = BeautifulSoup(html, "html.parser")
    title = (soup.title.string.strip() if soup.title and soup.title.string else "")[:180]
    meta_desc_tag = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    description = str(meta_desc_tag.get("content", "")).strip()[:400] if meta_desc_tag else ""
    text = soup.get_text(" ", strip=True)
    text_lower = text.lower()
    html_lower = html.lower()

    # Emails
    emails: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = str(a["href"]).strip()
        if href.lower().startswith("mailto:"):
            addr = href[7:].split("?")[0].strip().lower()
            if _EMAIL_RE.fullmatch(addr):
                emails.add(addr)
    for m in _EMAIL_RE.findall(text):
        emails.add(m.lower())
    for m in _OBF_EMAIL_RE.findall(text):
        emails.add(f"{m[0]}@{m[1]}.{m[2]}".lower())
    clean_emails = sorted(
        e
        for e in emails
        if not any(e.endswith(ext) for ext in _IGNORED_EMAIL_EXT)
        and not any(d in e for d in _IGNORED_EMAIL_DOMAINS)
    )[:15]

    # Phones
    phones: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = str(a["href"]).strip()
        if href.lower().startswith("tel:"):
            ph = re.sub(r"[^\d+]", "", href[4:])
            if 7 <= len(ph) <= 16:
                phones.add(ph)
    for m in _PHONE_RE.findall(text):
        digits = re.sub(r"\D", "", m)
        if 9 <= len(digits) <= 15:
            phones.add(m.strip())
    clean_phones = sorted(phones)[:10]

    # Social & WhatsApp links
    socials: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        href = urljoin(final_url, str(a["href"]).strip())
        hl = href.lower()
        if "facebook.com/" in hl and "facebook" not in socials:
            socials["facebook"] = href
        elif "instagram.com/" in hl and "instagram" not in socials:
            socials["instagram"] = href
        elif "linkedin.com/" in hl and "linkedin" not in socials:
            socials["linkedin"] = href
        elif ("twitter.com/" in hl or "x.com/" in hl) and "twitter" not in socials:
            socials["twitter"] = href
        elif ("wa.me/" in hl or "api.whatsapp.com" in hl) and "whatsapp" not in socials:
            socials["whatsapp"] = href

    # Tech / opportunity signals
    tech: list[str] = []
    for label, marker in (
        ("WordPress", "wp-content"),
        ("Shopify", "cdn.shopify.com"),
        ("Wix", "wixstatic.com"),
        ("Webflow", "webflow.com"),
        ("Next.js", "__next"),
        ("React", "react"),
        ("Squarespace", "squarespace.com"),
    ):
        if marker in html_lower:
            tech.append(label)

    has_booking = any(h in html_lower or h in text_lower for h in BOOKING_HINTS)
    has_whatsapp = "whatsapp" in socials or any(h in html_lower for h in WHATSAPP_HINTS)

    return {
        "url": final_url,
        "title": title,
        "description": description,
        "emails": clean_emails,
        "phones": clean_phones,
        "socials": socials,
        "tech_stack": tech,
        "has_booking": has_booking,
        "has_whatsapp": has_whatsapp,
        "text_sample": re.sub(r"\s+", " ", text)[:800],
    }


def compute_lead_score(biz: dict[str, Any], crawl: dict[str, Any] | None = None) -> dict[str, Any]:
    blob = " ".join(
        [
            str(biz.get("name") or ""),
            str(biz.get("category") or ""),
            str(biz.get("notes") or ""),
            str((crawl or {}).get("title") or ""),
            str((crawl or {}).get("description") or ""),
            str((crawl or {}).get("text_sample") or ""),
        ]
    ).lower()

    score = 30
    reasons: list[str] = []
    recommendation = "Responsive website modernization + automated lead capture"

    for niche, rec in HIGH_VALUE_NICHES.items():
        if niche in blob:
            score += 22
            reasons.append(f"High-value niche match: {niche}")
            recommendation = rec
            break

    has_site = bool(biz.get("website"))
    if not has_site:
        score += 18
        reasons.append("No website listed — strong greenfield redesign opportunity")
    elif crawl:
        if not crawl.get("has_booking"):
            score += 14
            reasons.append("No online booking CTA detected")
        if not crawl.get("has_whatsapp"):
            score += 10
            reasons.append("No WhatsApp quick-chat CTA detected")
        if any(t in (crawl.get("tech_stack") or []) for t in ("WordPress", "Wix", "Squarespace")):
            score += 8
            reasons.append(f"Legacy/template site detected ({', '.join(crawl['tech_stack'][:2])})")

    if biz.get("email") or (crawl and crawl.get("emails")):
        score += 8
        reasons.append("Direct email available")
    if biz.get("phone") or (crawl and crawl.get("phones")):
        score += 6
        reasons.append("Phone/WhatsApp reachable")

    score = max(0, min(100, score))
    tier = "HOT" if score >= 75 else "WARM" if score >= 50 else "COLD"
    return {
        "score": score,
        "tier": tier,
        "reasons": reasons,
        "recommended_service": recommendation,
    }


def enrich_and_score_business(business_id: int) -> dict[str, Any]:
    biz = get_business(business_id)
    crawl: dict[str, Any] | None = None
    crawl_error: str | None = None
    if biz.get("website"):
        try:
            crawl = crawl_website_contacts(biz["website"])
        except Exception as exc:
            crawl_error = str(exc)[:200]

    scoring = compute_lead_score(biz, crawl)
    patch: dict[str, Any] = {
        "lead_score": scoring["score"],
        "opportunity_score": scoring["score"],
        "is_populated": 1,
    }
    if biz.get("outreach_status") in (None, "", "New") and scoring["score"] >= 55:
        patch["outreach_status"] = "Qualified"

    added_contacts = 0
    if crawl:
        if not biz.get("email") and crawl["emails"]:
            patch["email"] = crawl["emails"][0]
        if not biz.get("phone") and crawl["phones"]:
            patch["phone"] = crawl["phones"][0]
        existing_emails = {str(c.get("email") or "").lower() for c in biz.get("contacts", [])}
        for em in crawl["emails"][:3]:
            if em.lower() not in existing_emails:
                add_contact(business_id, {"name": biz["name"], "title": "Website contact", "email": em, "source": "website_crawl"})
                added_contacts += 1

    note_block = f"\n\n[Enriched {now_iso()[:10]} · Score {scoring['score']} ({scoring['tier']})]\nRecommended: {scoring['recommended_service']}"
    if scoring["reasons"]:
        note_block += "\nSignals: " + "; ".join(scoring["reasons"])
    if crawl and crawl.get("tech_stack"):
        note_block += f"\nTech: {', '.join(crawl['tech_stack'])}"
    if crawl_error:
        note_block += f"\nCrawl note: {crawl_error}"
    patch["notes"] = (biz.get("notes") or "").strip() + note_block

    updated = update_business(business_id, patch)
    return {
        "business": updated,
        "scoring": scoring,
        "crawl": crawl,
        "crawl_error": crawl_error,
        "added_contacts": added_contacts,
    }


def score_all_unscored() -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM businesses WHERE COALESCE(lead_score, 0) = 0 ORDER BY id DESC LIMIT 200"
        ).fetchall()
    scored = 0
    hot = 0
    for r in rows:
        biz = dict(r)
        res = compute_lead_score(biz, None)
        update_business(
            biz["id"],
            {
                "lead_score": res["score"],
                "opportunity_score": res["score"],
                "outreach_status": "Qualified" if (biz.get("outreach_status") in (None, "", "New") and res["score"] >= 55) else biz.get("outreach_status") or "New",
            },
        )
        scored += 1
        if res["tier"] == "HOT":
            hot += 1
    return {"scored": scored, "hot": hot}


def launch_maps_scrape(query: str, city: str = "", max_results: int = 20) -> dict[str, Any]:
    q = query.strip()
    c = city.strip()
    if not q and not c:
        raise ValueError("query is required")
    if _sm is None:
        return {"started": False, "error": "Scrapers manager is unavailable in this environment."}
    try:
        res = _sm.launch_pymapscraper_subprocess(q, city=c, max_places=max_results)
        if res.get("status") == "already_running":
            return {"started": False, "query": f"{q} {c}".strip(), "error": res.get("error", "Maps scraper already running")}
        if res.get("error"):
            return {"started": False, "query": f"{q} {c}".strip(), "error": str(res["error"])}
        return {"started": True, "query": f"{q} {c}".strip(), "result": res}
    except Exception as exc:
        return {"started": False, "query": f"{q} {c}".strip(), "error": str(exc)}
