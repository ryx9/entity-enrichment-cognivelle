import re
from datetime import time
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RoleType = Literal["ai_ml", "web", "general"]
ATS = Literal["greenhouse", "lever", "ashby"]
JobSource = Literal[
    "hn", "remoteok", "wwr", "remotive", "himalayas", "jobicy", "arbeitnow",
    "greenhouse", "lever", "ashby", "show_hn", "product_hunt", "yc_launches",
    "funding_news", "working_nomads",
]


class ConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GroqConfig(ConfigModel):
    small_model: str = Field(min_length=1)
    large_model: str = Field(min_length=1)
    max_input_tokens: int = Field(ge=1)
    small_max_completion_tokens: int = Field(ge=1)
    large_max_completion_tokens: int = Field(ge=1)
    tokens_per_minute: int = Field(ge=1)

    @model_validator(mode="after")
    def validate_token_budget(self) -> "GroqConfig":
        max_completion = max(
            self.small_max_completion_tokens, self.large_max_completion_tokens
        )
        if self.max_input_tokens + max_completion > self.tokens_per_minute:
            raise ValueError("one full request must fit within tokens_per_minute")
        return self


class SendWindow(ConfigModel):
    start: time | None
    end: time | None
    timezone: str

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as error:
            raise ValueError("expected an IANA timezone") from error
        return value

    @model_validator(mode="after")
    def validate_times(self) -> "SendWindow":
        if self.start is None and self.end is None:
            return self
        if self.start is None or self.end is None:
            raise ValueError("set both send times or leave both unset for all-day sending")
        if self.start.tzinfo or self.end.tzinfo or self.start >= self.end:
            raise ValueError("expected local start and end times in increasing order")
        return self


class Config(ConfigModel):
    database_path: Path
    groq: GroqConfig
    auto_approve_sheet_leads: bool = False
    target_early_career: bool = False
    candidate_country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    fit_threshold: int = Field(ge=0, le=100)
    daily_send_cap: int = Field(ge=1)
    send_window: SendWindow
    follow_up_delay_days: int = Field(ge=1)
    dedupe_window_days: int = Field(ge=1)
    poll_interval_minutes: int = Field(ge=1)
    enabled_sources: list[JobSource]
    ats_company_slugs: dict[ATS, list[str]]
    role_keywords: dict[RoleType, list[str]]

    @field_validator("ats_company_slugs")
    @classmethod
    def validate_slugs(cls, boards: dict[ATS, list[str]]) -> dict[ATS, list[str]]:
        for provider, slugs in boards.items():
            pattern = r"(?:eu/)?[a-zA-Z0-9_-]+" if provider == "lever" else r"[a-zA-Z0-9_-]+"
            if any(not re.fullmatch(pattern, slug) for slug in slugs):
                raise ValueError(f"invalid {provider} board slug")
        return boards


def load_config(path: Path) -> Config:
    with path.open(encoding="utf-8") as stream:
        config = Config.model_validate(yaml.safe_load(stream))
    config.database_path = path.parent / config.database_path
    return config
