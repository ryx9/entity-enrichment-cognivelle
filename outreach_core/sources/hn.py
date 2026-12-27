import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote

from outreach_core.pipeline.normalize import TextParser, explicitly_remote, web_url
from outreach_core.sources.job_http import JobHTTP, SourceError, decode_json
from outreach_core.sources.job_types import JobLead, job, parse_items, records

ALGOLIA = "https://hn.algolia.com/api/v1"
FIREBASE = "https://hacker-news.firebaseio.com/v0"
HN = "https://news.ycombinator.com/item?id="
HN_ID = re.compile(r"[0-9]{1,15}")


def hn_id(value: Any) -> str:
    value = str(value)
    if not HN_ID.fullmatch(value):
        raise ValueError("Invalid HN item ID")
    return value


def hiring_comment(item: dict[str, Any]) -> JobLead | None:
    html = item.get("text")
    if not html or item.get("type") != "comment":
        return None
    parser = TextParser()
    parser.feed(html)
    parser.close()
    text = "".join(parser.parts).strip()
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines or not explicitly_remote(lines[0]):
        return None
    fields = [part.strip() for part in lines[0].split("|")]
    company = fields[0].split("(", 1)[0].strip()
    roles = [
        part for part in fields[1:] if re.search(
            r"engineer|developer|designer|scientist|manager|research|devops|analyst|security|lead",
            part, re.I,
        )
    ]
    role = (roles[0] if roles else "Open roles")[:300]
    item_id = hn_id(item["id"])
    email = next((url[7:].split("?", 1)[0] for url in parser.links if url.startswith("mailto:")), "")
    return job(
        "hn", "Hacker News", item_id, company, HN + item_id, role=role,
        location=next((part for part in fields[1:] if explicitly_remote(part)), ""),
        email=email, description=text,
    )


def hiring_jobs(http: JobHTTP) -> Iterable[JobLead]:
    search = decode_json(http.request("hn", f"{ALGOLIA}/search_by_date", params={
        "query": "Who is hiring?", "tags": "story,author_whoishiring", "hitsPerPage": 10,
    }))
    for hit in records(search, "hits"):
        if isinstance(hit, dict) and str(hit.get("title", "")).casefold().startswith("ask hn: who is hiring?"):
            try:
                item_id = hn_id(hit.get("objectID"))
            except ValueError:
                continue
            thread = decode_json(http.request("hn", f"{ALGOLIA}/items/{item_id}"))
            return parse_items("hn", records(thread, "children"), hiring_comment)
    raise SourceError("No official HN hiring thread found")


def show_hn(http: JobHTTP) -> Iterable[JobLead]:
    def fetch() -> Iterable[JobLead]:
        ids = records(decode_json(http.request("show_hn", f"{FIREBASE}/showstories.json")))
        failures = 0
        for value in ids[:20]:
            try:
                item_id = hn_id(value)
            except ValueError:
                continue
            try:
                item = decode_json(http.request("show_hn", f"{FIREBASE}/item/{item_id}.json"))
            except SourceError:
                failures += 1
                continue
            yield from parse_items("show_hn", [item], show_story)
        if failures:
            raise SourceError(f"{failures} Show HN item(s) were unavailable")

    return fetch()


def show_story(item: dict[str, Any]) -> JobLead | None:
    if item.get("dead") or item.get("deleted"):
        return None
    header = str(item.get("title", ""))
    if not header.lower().startswith("show hn:"):
        return None
    title = header.split(":", 1)[1].strip()
    company = re.split(r"\s+[–—-]\s+|:\s+", title, maxsplit=1)[0]
    item_id = hn_id(item["id"])
    website = str(item.get("url") or "")
    if website and not web_url(website):
        website = ""
    launch = job(
        "show_hn", "Hacker News", item_id, company, HN + item_id,
        description=f"{title}\n{item.get('text') or ''}", website=website, remote=None, apply_through_source=True,
    )
    author = item.get("by")
    published = item.get("time")
    return launch.model_copy(update={
        "maker_url": f"https://news.ycombinator.com/user?id={quote(author, safe='')}" if isinstance(author, str) and author else "",
        "published_at": published if type(published) is int and published > 0 else None,
    })
