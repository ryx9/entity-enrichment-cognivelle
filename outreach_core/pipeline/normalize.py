import re
import unicodedata
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from email_validator import EmailNotValidError, validate_email


def usable_contact(email: str) -> str:
    try:
        return validate_email(email.strip(), check_deliverability=False).normalized
    except EmailNotValidError:
        return ""


class TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.links: list[str] = []
        self.hidden: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.hidden:
            return
        if tag in {"script", "style", "template", "noscript"}:
            self.hidden = tag
            return
        if tag in {"p", "br", "li", "div", "h1", "h2", "h3"}:
            self.parts.append("\n")
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag == self.hidden:
            self.hidden = None

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def plain_text(value: str) -> str:
    parser = TextParser()
    parser.feed(value)
    parser.close()
    return " ".join("".join(parser.parts).split())


def web_url(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        return bool(
            parsed.scheme in {"https", "http"} and parsed.hostname
            and parsed.username is None and parsed.password is None
        )
    except ValueError:
        return False


def domain_for(value: str) -> str:
    return (urlsplit(value).hostname or "").lower().rstrip(".").removeprefix("www.") if web_url(value) else ""


def canonical_url(value: str) -> str:
    parsed = urlsplit(value)
    # Keep application identifiers and strip marketing query parameters only.
    query = sorted(
        (key, val) for key, val in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in {"fbclid", "gclid"}
    )
    return urlunsplit(("", parsed.netloc.lower(), parsed.path.rstrip("/") or "/", urlencode(query), ""))


def identity(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.findall(r"\w+", normalized))


def explicitly_remote(value: str) -> bool:
    return bool(
        re.search(r"\bremote\b|\bwork from home\b|\bdistributed\b", value, re.I)
        and not re.search(r"\b(no|not) remote\b|\b(remote[- ]only not|non[- ]remote)\b", value, re.I)
    )
