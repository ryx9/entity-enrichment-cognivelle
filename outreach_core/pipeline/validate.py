import re
import unicodedata

from pydantic import BaseModel, ConfigDict, Field

from outreach_core.pipeline.normalize import identity

URL = re.compile(r"https?://[^\s<>\[\]{}]+", re.I)
WORD = re.compile(r"\b[\w]+(?:['’\-][\w]+)*\b")
EMOJI = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u20E3]")
PLACEHOLDER = re.compile(r"\[[^\]]*\]|\{[^}]*\}|<[^>]*>|\b(?:YOUR NAME|COMPANY NAME|INSERT HERE|TBD)\b", re.I)
BANNED = (
    "i hope this finds you well", "i hope this email finds you well",
    "i hope this message finds you well",
    "hope you are doing well", "hope you're doing well", "to whom it may concern",
    "dear hiring manager",
)
EXTRA_ASK = re.compile(
    r"(?:^|[.!\n;]\s*)(?:please\b|let me know\b|feel free to\b|"
    r"would you\b|could you\b|can you\b|send me\b|tell me\b|"
    r"take a look\b|schedule\b|reply\b|check out\b)", re.I,
)
MARKDOWN = re.compile(r"(?m)^\s*(?:#{1,6}\s|[-*+]\s|>\s|\d+[.)]\s)|```|\*\*")


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(max_length=200)
    body: str = Field(max_length=3000)


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    supported: bool = Field(strict=True)
    issue: str = Field(max_length=220)


def validate_draft(draft: Draft, company: str) -> list[str]:
    errors = []
    subject, body = draft.subject, draft.body
    message = f"{subject}\n{body}"
    subject_clean = subject.strip()
    if not subject_clean or len(subject_clean) >= 70 or "\n" in subject or "\r" in subject:
        errors.append("Use a single subject line with fewer than 70 characters")
    if any(unicodedata.category(char).startswith("C") and char != "\n" for char in message):
        errors.append("Remove control or invisible characters")
    without_urls = URL.sub(" URL ", body)
    if not 30 <= len(WORD.findall(without_urls)) <= 65:
        errors.append("Keep the email body at 30 to 65 words")
    if any(value in message for value in ("[", "]", "{", "}", "<", ">")) or PLACEHOLDER.search(message):
        errors.append("Remove placeholders and markup")
    if MARKDOWN.search(message) or EMOJI.search(message):
        errors.append("Use plain text without formatting or emoji")
    normalized = " ".join(message.casefold().replace("’", "'").split())
    if any(phrase in normalized for phrase in BANNED):
        errors.append("Remove stock greetings")
    if f" {identity(company)} " not in f" {identity(body)} ":
        errors.append("Mention the company name in the email body")
    extra_link = re.search(r"\b(?:www\.|mailto:)", f"{subject} {without_urls}", re.I)
    if URL.search(message) or extra_link:
        errors.append("Remove links")
    if "\u2014" in message:
        errors.append("Remove em dashes")
    if re.search(r"\b(?:projects?|portfolio|case study|github)\b", normalized):
        errors.append("Remove project and portfolio mentions")
    if not re.search(r"\battached\b.{0,35}\b(?:cv|resume|résumé)\b|\b(?:cv|resume|résumé)\b.{0,35}\battached\b", normalized):
        errors.append("Refer to the attached CV")
    if re.search(r"\b(?:time zone|timezone|overlapping hours)\b", normalized):
        errors.append("Remove timezone and working-hours statements")
    content = body.rstrip()
    lines = content.splitlines()
    ask = lines[-1].strip() if lines else ""
    earlier = "\n".join(lines[:-1])
    if content.count("?") != 1 or not ask.endswith("?") or EXTRA_ASK.search(earlier):
        errors.append("End with exactly one clear request as a standalone question")
    return errors
