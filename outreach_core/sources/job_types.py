import logging
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from pydantic import BaseModel, Field, field_validator

from outreach_core.pipeline.normalize import domain_for, plain_text, web_url
from outreach_core.sources.job_http import SourceError

logger = logging.getLogger(__name__)


class JobLead(BaseModel):
    source: str
    external_id: str = Field(min_length=1, max_length=1000)
    company: str = Field(min_length=1, max_length=300)
    source_link: str = Field(max_length=2500)
    role: str = Field(default="", max_length=300)
    location: str = Field(default="", max_length=300)
    domain: str = ""
    website: str = ""
    maker_url: str = ""
    published_at: int | None = None
    contact_email: str = ""
    remote: bool | None = None
    raw_text: str = Field(default="", max_length=20000)
    attribution: str
    batch: str = ""
    apply_through_source: bool = False
    expires_at: int | None = Field(default=None, ge=0, le=253402300799)

    @field_validator("source_link")
    @classmethod
    def check_link(cls, value: str) -> str:
        if not web_url(value):
            raise ValueError("expected a public listing URL")
        return value


def job(
    source: str, attribution: str, item_id: Any, company: Any, link: Any, *,
    role: Any = "", location: Any = "", description: Any = "", website: Any = "",
    email: str = "", remote: bool | None = True,
    apply_through_source: bool = False, expires_at: int | None = None, batch: Any = "",
) -> JobLead:
    if not item_id and not link:
        raise ValueError("missing source identity")
    if not isinstance(company, str) or not company.strip():
        raise ValueError("missing company")
    if remote is True and (not isinstance(role, str) or not role.strip()):
        raise ValueError("missing role")
    return JobLead(
        source=source, external_id=str(item_id or link), company=company.strip(),
        source_link=link, role=str(role or "").strip(), location=str(location or "")[:300],
        raw_text=plain_text(str(description or "")[:50000])[:20000], attribution=attribution,
        apply_through_source=apply_through_source, expires_at=expires_at, batch=str(batch or ""),
        domain=domain_for(str(website or "")), website=str(website) if web_url(str(website or "")) else "",
        contact_email=email, remote=remote,
    )


def parse_items(
    source: str, items: Iterable[Any], parser: Callable[[dict[str, Any]], JobLead | None],
) -> Iterator[JobLead]:
    skipped = 0
    for item in items:
        if not isinstance(item, dict):
            skipped += 1
            continue
        try:
            result = parser(item)
        except (AttributeError, KeyError, TypeError, ValueError):
            skipped += 1
        else:
            if result is not None:
                yield result
    if skipped:
        logger.warning("Job source %s skipped %d malformed records", source, skipped)


def records(payload: Any, key: str | None = None) -> list[Any]:
    if key is not None:
        payload = payload.get(key) if isinstance(payload, dict) else None
    if not isinstance(payload, list):
        raise SourceError("Unexpected source response schema")
    return payload
