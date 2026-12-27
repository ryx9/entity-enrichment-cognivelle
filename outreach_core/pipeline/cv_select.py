import re

from pydantic import BaseModel

from outreach_core.models import RoleType
from outreach_core.pipeline.normalize import identity

ROLES: tuple[RoleType, ...] = ("general", "ai_ml", "web")


class CVChoice(BaseModel):
    role_type: RoleType
    reason: str


def keyword_evidence(
    role: str, description: str, keywords: dict[RoleType, list[str]],
) -> dict[RoleType, tuple[int, list[str]]]:
    title, body = identity(role), identity(description)
    scores: dict[RoleType, tuple[int, list[str]]] = {}
    for category in ROLES:
        matches: list[str] = []
        weight = 0
        for keyword in dict.fromkeys(identity(value) for value in keywords.get(category, [])):
            if not keyword:
                continue
            pattern = r"(?<!\w)" + re.escape(keyword) + r"(?!\w)"
            if re.search(pattern, title):
                points = 4
            elif re.search(pattern, body):
                points = 1
            else:
                continue
            matches.append(keyword)
            weight += points
        scores[category] = (weight, matches)
    return scores


def select_cv(
    evidence: dict[RoleType, tuple[int, list[str]]], classification: RoleType | None = None,
) -> CVChoice:
    best = max(weight for weight, _ in evidence.values())
    if best == 0:
        return CVChoice(role_type="general", reason="No configured keywords matched")
    candidates = [
        category for category in ROLES
        if evidence[category][0] > 0 and best - evidence[category][0] <= 1
    ]
    if len(candidates) == 1:
        winner = candidates[0]
        terms = ", ".join(evidence[winner][1])
        return CVChoice(role_type=winner, reason=f"Strongest keyword match: {terms}")
    if classification in candidates:
        return CVChoice(role_type=classification, reason="GPT-OSS classified a close keyword match")
    return CVChoice(role_type="general", reason="Close keyword match without a decisive classification")
