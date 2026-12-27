from collections.abc import Iterable
from typing import Any

import feedparser

from outreach_core.sources.job_http import JobHTTP, SourceError, decode_json
from outreach_core.sources.job_types import JobLead, job, parse_items, records

BOARDS = {
    "remoteok": ("Remote OK", "https://remoteok.com/api", None),
    "remotive": ("Remotive", "https://remotive.com/api/remote-jobs", "jobs"),
    "himalayas": ("Himalayas", "https://himalayas.app/jobs/api", "jobs"),
    "jobicy": ("Jobicy", "https://jobicy.com/api/jobs", "jobs"),
    "working_nomads": ("Working Nomads", "https://www.workingnomads.com/api/exposed_jobs/", None),
    "arbeitnow": ("Arbeitnow", "https://www.arbeitnow.com/api/job-board-api", "data"),
}
WWR = "https://weworkremotely.com/remote-jobs.rss"


def feed_entries(content: bytes) -> list[Any]:
    parsed = feedparser.parse(content)
    if not parsed.version or (parsed.bozo and not parsed.entries):
        raise SourceError("Source returned an invalid RSS or Atom feed")
    return parsed.entries


def wwr_jobs(http: JobHTTP) -> Iterable[JobLead]:
    def parse(item: dict[str, Any]) -> JobLead:
        company, _, role = item["title"].partition(": ")
        if not role:
            role = item["title"]
        link = item["link"]
        return job(
            "wwr", "We Work Remotely", item.get("id"), item.get("company") or company, link,
            role=role, location=item.get("region"),
            description=item.get("summary"), apply_through_source=True,
        )

    return parse_items("wwr", feed_entries(http.request("wwr", WWR)), parse)


def parse_board(source: str, label: str, item: dict[str, Any]) -> JobLead | None:
    if source == "remoteok":
        if "legal" in item:
            return None
        return job(
            source, label, item.get("id"), item["company"], item["url"],
            role=item["position"], location=item.get("location"), description=item.get("description"),
        )
    if source == "remotive":
        return job(
            source, label, item.get("id"), item["company_name"], item["url"],
            role=item["title"], description=item.get("description"),
            location=item.get("candidate_required_location"),
        )
    if source == "himalayas":
        restrictions = item.get("locationRestrictions") or []
        return job(
            source, label, item.get("guid"), item["companyName"],
            item.get("applicationLink") or item.get("guid"), role=item["title"],
            location=", ".join(str(value) for value in restrictions),
            description=item.get("description"), website=item.get("companyWebsite"),
            apply_through_source=True, expires_at=item.get("expiryDate") or None,
        )
    if source == "jobicy":
        return job(
            source, label, item.get("id"), item["companyName"], item["url"],
            role=item["jobTitle"], location=item.get("jobGeo"), description=item.get("jobDescription"),
        )
    if source == "working_nomads":
        return job(
            source, label, item["url"], item["company_name"], item["url"],
            role=item["title"], location=item.get("location"), description=item.get("description"),
        )
    if item.get("remote") is not True:
        return None
    return job(
        source, label, item.get("slug"), item["company_name"], item["url"],
        role=item["title"], location=item.get("location"), description=item.get("description"),
    )


def board_jobs(http: JobHTTP, source: str) -> Iterable[JobLead]:
    label, url, key = BOARDS[source]
    params = {"limit": 20} if source == "himalayas" else ({"count": 100} if source == "jobicy" else {})
    # Remotive's allowance includes failed attempts. Retry on a subsequent eligible poll.
    response = decode_json(http.request(source, url, params=params, retry=source != "remotive"))
    return parse_items(source, records(response, key), lambda item: parse_board(source, label, item))
