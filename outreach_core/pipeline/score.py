import json
import re
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from outreach_core.llm.groq_pool import GroqPool
from outreach_core.models import Config, RoleType
from outreach_core.pipeline.cv_select import ROLES
from outreach_core.pipeline.eligibility import location_restriction
from outreach_core.pipeline.normalize import explicitly_remote

SCORE_PROMPT = Path(__file__).resolve().parents[2] / "prompts" / "score.txt"
NONREMOTE = re.compile(
    r"\b(?:no remote|not remote|non[- ]remote|on[- ]?site only|in[- ]office only)\b", re.I,
)


class Candidate(BaseModel):
    id: str
    company: str
    domain: str
    role: str = ""
    source: str
    first_seen: str
    source_link: str = ""
    website: str = ""
    contact_name: str = ""
    contact_email: str = ""
    raw_text: str = ""
    location: str = ""
    remote: bool | None = None
    apply_through_source: bool = False


class Score(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fit: int = Field(ge=0, le=100, strict=True)
    is_remote: bool = Field(strict=True)
    role_type: RoleType
    reason: str = Field(min_length=1, pattern=r"\S")

    @field_validator("reason")
    @classmethod
    def limit_reason(cls, value: str) -> str:
        return " ".join(value.split())[:320]


def reject_nonremote(lead: Candidate) -> Score | None:
    if lead.remote is False or NONREMOTE.search(f"{lead.role} {lead.location}"):
        return Score(
            fit=0, is_remote=False, role_type="general",
            reason="The supplied listing explicitly excludes remote work",
        )
    return None


def remote_rejection(lead: Candidate, config: Config) -> Score | None:
    if lead.source == "sheet":
        return None
    rejected = reject_nonremote(lead)
    if rejected or not config.candidate_country:
        return rejected
    reason = location_restriction(lead.role, lead.location, lead.raw_text, config.candidate_country)
    if reason:
        return Score(fit=0, is_remote=False, role_type="general", reason=reason)
    return None


def profile_context(directory: Path) -> dict[str, str]:
    context = {}
    for role in ROLES:
        path = directory / f"{role}.profile.yaml"
        if not path.is_file():
            continue
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("role_type") != role:
            raise ValueError(f"Expected role_type {role} in its CV profile")
        summary = data.get("summary", "")
        skills = data.get("skills", [])
        if not isinstance(summary, str) or not isinstance(skills, list) or any(
            not isinstance(skill, str) for skill in skills
        ):
            raise ValueError(f"Invalid summary or skills in {role} CV profile")
        context[role] = " ".join([", ".join(skills), summary]).strip()[:230]
    return context


async def score_lead(
    pool: GroqPool, lead: Candidate, config: Config, enriched: str,
    profiles: dict[str, str], instructions: str,
) -> Score:
    header = {
        "company": lead.company[:180], "role": lead.role[:180], "location": lead.location[:160],
        "source_remote": lead.remote, "remote_verified_by_operator": lead.source == "sheet", "country": config.candidate_country,
        "timezone": config.send_window.timezone, "early_career": config.target_early_career,
        "cv_profile_evidence": profiles,
    }
    context = (
        f"Lead: {json.dumps(header, ensure_ascii=False)}\n"
        f"Listing or notes: {lead.raw_text[:1050]}\nCompany site: {enriched}"
    )
    score = await pool.complete(Score, tier="small", instructions=instructions, context=context)
    if lead.source == "sheet":
        return score.model_copy(update={"is_remote": True})
    # Positive evidence must exist in the lead, even when the model returns true.
    known_remote = lead.remote is True or explicitly_remote(
        f"{lead.role} {lead.location} {lead.raw_text}"
    )
    if score.is_remote and not known_remote:
        return score.model_copy(update={
            "is_remote": False, "reason": "Lead text does not establish remote eligibility",
        })
    return score
