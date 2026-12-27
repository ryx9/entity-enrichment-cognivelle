from outreach_core.pipeline.normalize import identity
from outreach_core.sources.sheet import LeadInput


def founder_collaboration(payload: str | None) -> bool:
    """Whether a manually selected Sheet lead must never be auto-approved."""
    if not payload:
        return False
    try:
        lead = LeadInput.model_validate_json(payload)
    except ValueError:
        return False
    return identity(lead.role_hint) == "founder collaboration"
