import logging
from collections.abc import Iterator
from typing import Any

from outreach_core.models import ATS
from outreach_core.pipeline.normalize import explicitly_remote
from outreach_core.sources.job_http import JobHTTP, SourceError, decode_json
from outreach_core.sources.job_types import JobLead, job, parse_items, records

logger = logging.getLogger(__name__)


def board_payload(http: JobHTTP, source: ATS, slug: str) -> list[Any]:
    if source == "greenhouse":
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
        return records(decode_json(http.request(source, url, params={"content": "true"})), "jobs")
    if source == "ashby":
        url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
        return records(decode_json(http.request(source, url)), "jobs")
    site = "api.eu.lever.co" if slug.startswith("eu/") else "api.lever.co"
    url = f"https://{site}/v0/postings/{slug.removeprefix('eu/')}"
    return records(decode_json(http.request(source, url, params={"mode": "json"})))


def parse_posting(source: ATS, slug: str, item: dict[str, Any]) -> JobLead | None:
    company = slug.removeprefix("eu/")
    if source == "greenhouse":
        location = (item.get("location") or {}).get("name", "")
        title = item["title"]
        if not explicitly_remote(f"{title} {location}"):
            return None
        return job(
            source, "Greenhouse", f"{slug}:{item['id']}", item.get("company_name") or company,
            item["absolute_url"], role=title, location=location, description=item.get("content"),
        )
    if source == "lever":
        location = (item.get("categories") or {}).get("location", "")
        workplace = item.get("workplaceType")
        title = item["text"]
        if workplace != "remote" and (
            workplace in {"on-site", "hybrid"} or not explicitly_remote(f"{title} {location}")
        ):
            return None
        return job(
            source, "Lever", f"{slug}:{item['id']}", company, item["hostedUrl"], role=title,
            location=location, description=item.get("descriptionPlain") or item.get("description"),
        )
    if item.get("isListed") is False:
        return None
    workplace = item.get("workplaceType")
    is_remote = workplace == "Remote" if workplace else item.get("isRemote") is True
    if not is_remote:
        return None
    return job(
        source, "Ashby", item.get("id") and f"{slug}:{item['id']}", company,
        item["jobUrl"], role=item["title"], location=item.get("location"),
        description=item.get("descriptionPlain") or item.get("descriptionHtml"),
    )


def ats_jobs(http: JobHTTP, source: ATS, slugs: list[str]) -> Iterator[JobLead]:
    failures = 0
    for slug in slugs:
        try:
            items = board_payload(http, source, slug)
        except SourceError as error:
            failures += 1
            logger.warning("ATS %s board %s: %s", source, slug, error)
            continue
        yield from parse_items(source, items, lambda item: parse_posting(source, slug, item))
    if failures:
        raise SourceError(f"{source}: {failures} board(s) were unavailable")
