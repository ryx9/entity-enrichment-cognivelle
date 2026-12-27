import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

from protego import Protego

from outreach_core.sources.feeds import feed_entries
from outreach_core.sources.job_http import USER_AGENT, JobHTTP, SourceError, decode_json
from outreach_core.sources.job_types import JobLead, job, parse_items, records

PRODUCT_HUNT = "https://api.producthunt.com/v2/api/graphql"
YC = "https://www.ycombinator.com"
FUNDING_FEED = "https://techcrunch.com/category/venture/feed/"
PRODUCT_QUERY = """
query RecentLaunches {
  posts(first: 20, order: NEWEST) {
    nodes { id name tagline description url website }
  }
}
"""
FUNDING_HEADLINE = re.compile(
    r"^(?P<company>.{2,100}?)\s+(?:raises|lands|secures|nabs|bags|closes|snags|receives)"
    r"\s+(?=.*(?:\$|€|£|funding|round|seed|series\s+[a-z]))",
    re.I,
)
EARLY_FUNDING_STAGE = re.compile(r"\b(?:pre[- ]seed|seed|series\s+a)\b", re.I)
INVESTOR_OR_FUND = re.compile(
    r"\b(?:backer|capital|ventures?|fund|investor|partners?)\b", re.I,
)


def early_startup_funding(company: str, headline: str) -> bool:
    return bool(
        EARLY_FUNDING_STAGE.search(headline)
        and not INVESTOR_OR_FUND.search(company)
    )


def product_hunt(http: JobHTTP, token: str) -> Iterable[JobLead]:
    if not token:
        raise SourceError("Set PRODUCT_HUNT_TOKEN for the Product Hunt feed")
    response = decode_json(http.request(
        "product_hunt", PRODUCT_HUNT, method="POST", json={"query": PRODUCT_QUERY},
        headers={"Authorization": f"Bearer {token}"},
    ))
    if not isinstance(response, dict) or response.get("errors"):
        raise SourceError("Product Hunt returned a GraphQL error")
    try:
        items = records(response["data"]["posts"], "nodes")
    except (KeyError, TypeError):
        raise SourceError("Unexpected Product Hunt response schema") from None
    return parse_items("product_hunt", items, lambda item: job(
        "product_hunt", "Product Hunt", item["id"], item["name"], item["url"],
        description=item.get("description") or item.get("tagline"),
        website=item.get("website"), remote=None,
    ))


def yc_launches(http: JobHTTP) -> Iterable[JobLead]:
    url = f"{YC}/launches"
    rules = http.request("yc_launches", f"{YC}/robots.txt").decode("utf-8", errors="replace")
    if "<html" in rules.lower():
        raise SourceError("YC returned an invalid robots.txt")
    robots = Protego.parse(rules)
    if not robots.can_fetch(url, USER_AGENT):
        raise SourceError("YC robots.txt disallows the launches page")
    payload = decode_json(http.request("yc_launches", url))

    def parse(item: dict[str, Any]) -> JobLead:
        company = item["company"]
        link = item["search_path"]
        parsed = urlsplit(link)
        if parsed.hostname != "www.ycombinator.com" or not parsed.path.startswith("/launches/"):
            raise ValueError("Expected a public YC launch URL")
        return job(
            "yc_launches", "Launch YC", item["id"], company["name"], link,
            description=f"{item.get('title') or ''} {item.get('tagline') or ''}",
            website=company.get("url"), remote=None, batch=company.get("batch"),
        )

    return parse_items("yc_launches", records(payload, "hits"), parse)


def funding_news(http: JobHTTP) -> Iterable[JobLead]:
    def parse(item: dict[str, Any]) -> JobLead | None:
        title = item["title"]
        match = FUNDING_HEADLINE.search(title)
        company = match["company"] if match else ""
        # A fund raise by an investor is not an early startup lead.  Requiring an
        # explicit early stage also avoids surfacing mature-company financings.
        if not match or not early_startup_funding(company, title):
            return None
        return job(
            "funding_news", "TechCrunch", item.get("id"), company, item["link"],
            description=title, remote=None,
        )

    return parse_items("funding_news", feed_entries(http.request("funding_news", FUNDING_FEED)), parse)
