import logging
import sqlite3
from time import sleep, time
from urllib.parse import urljoin

import dns.resolver
import httpx
from protego import Protego

from outreach_core.pipeline.normalize import TextParser, domain_for
from outreach_core.sources.job_http import USER_AGENT
from outreach_core.sources.sheet_validation import (
    RETRYABLE,
    InvalidLead,
    ValidationUnavailable,
    public_ip,
    website_url,
)

logger = logging.getLogger(__name__)
TTL = 7 * 86400
MAX_PAGE = 512 * 1024
BLOCKED = {
    "linkedin.com", "indeed.com", "glassdoor.com", "wellfound.com",
    "workatastartup.com", "x.com", "twitter.com", "ycombinator.com",
}
REDIRECTS = {301, 302, 303, 307, 308}


class WebsiteEnricher:
    def __init__(self, client: httpx.Client, resolver: dns.resolver.Resolver) -> None:
        self.client = client
        self.resolver = resolver
        self.robots: dict[str, Protego | None] = {}
        self.addresses: dict[str, str] = {}

    def fetch(self, url: httpx.URL) -> tuple[int, str]:
        host = url.raw_host.decode("ascii")
        if host not in self.addresses:
            self.addresses[host] = public_ip(self.resolver, host)
        for attempt in range(3):
            try:
                with self.client.stream(
                    "GET", url.copy_with(host=self.addresses[host]),
                    headers={"Host": url.netloc.decode("ascii"), "User-Agent": USER_AGENT,
                             "Connection": "close"},
                    extensions={"sni_hostname": host}, follow_redirects=False, timeout=8,
                ) as response:
                    code = response.status_code
                    if code in REDIRECTS:
                        return code, response.headers.get("location", "")
                    if code not in RETRYABLE:
                        logger.info("Company website returned HTTP %d", code)
                        if code != 200:
                            return code, ""
                        content = bytearray()
                        for chunk in response.iter_bytes(chunk_size=16384):
                            content.extend(chunk[:MAX_PAGE - len(content)])
                            if len(content) == MAX_PAGE:
                                break
                        encoding = response.encoding or "utf-8"
                        return code, content.decode(encoding, errors="replace")
            except httpx.RequestError:
                pass
            logger.warning("Company website fetch failed attempt=%d", attempt + 1)
            if attempt < 2:
                sleep(0.5 * 2**attempt)
        raise ValidationUnavailable("Company website temporarily unavailable")

    def allowed(self, url: httpx.URL) -> bool:
        robots_url = url.copy_with(path="/robots.txt", query=None, fragment=None)
        origin = str(robots_url)
        if origin not in self.robots:
            code, text = self.fetch(robots_url)
            if code in REDIRECTS and text:
                redirected = website_url(urljoin(origin, text))
                if redirected.scheme == url.scheme and redirected.netloc == url.netloc:
                    code, text = self.fetch(redirected)
            if code == 404:
                self.robots[origin] = Protego.parse("")
            elif code == 200 and "<html" not in text.lower() and len(text) < MAX_PAGE:
                self.robots[origin] = Protego.parse(text)
            else:
                self.robots[origin] = None
        rules = self.robots[origin]
        return bool(rules is not None and rules.can_fetch(str(url), USER_AGENT))

    def page(self, url: httpx.URL, domain: str) -> tuple[httpx.URL, TextParser | None]:
        for _ in range(4):
            if domain_for(str(url)) != domain or not self.allowed(url):
                return url, None
            code, text = self.fetch(url)
            if code in REDIRECTS and text:
                url = website_url(urljoin(str(url), text))
                continue
            if code != 200:
                return url, None
            parsed = TextParser()
            parsed.feed(text)
            parsed.close()
            return url, parsed
        return url, None

    def extract(self, website: str) -> str:
        domain = domain_for(website)
        if not domain or any(domain == host or domain.endswith("." + host) for host in BLOCKED):
            return ""
        homepage = website_url(website).copy_with(path="/", query=None, fragment=None)
        homepage, parsed = self.page(homepage, domain)
        if parsed is None:
            return ""
        main_text = page_text(parsed)
        about = homepage.join("/about")
        for link in parsed.links:
            candidate = homepage.join(link)
            if candidate.path.rstrip("/").lower() in {"/about", "/about-us", "/company/about"}:
                if domain_for(str(candidate)) == domain:
                    about = website_url(str(candidate))
                    break
        try:
            _, about_page = self.page(about, domain)
        except (InvalidLead, ValidationUnavailable):
            logger.info("Company about page unavailable")
            about_page = None
        if not about_page:
            return main_text[:2000]
        about_text = page_text(about_page)
        return (main_text[:1000] + "\n" + about_text).strip()[:2000]


def page_text(parser: TextParser) -> str:
    return " ".join("".join(parser.parts).split())


def company_text(
    db: sqlite3.Connection, website: str, enrich: WebsiteEnricher | None,
) -> str:
    domain = domain_for(website)
    if not domain:
        return ""
    now = int(time())
    cached = db.execute(
        "SELECT text, fetched_at FROM company_context WHERE domain = ?", (domain,),
    ).fetchone()
    if cached and (now - cached[1] < TTL or enrich is None):
        return cached[0]
    if enrich is None:
        return ""
    try:
        text = enrich.extract(website)
    except (InvalidLead, ValidationUnavailable, ValueError, httpx.InvalidURL):
        logger.info("Company website enrichment unavailable")
        return cached[0] if cached else ""
    with db:
        db.execute(
            """INSERT INTO company_context VALUES (?, ?, ?)
               ON CONFLICT(domain) DO UPDATE SET text=excluded.text,fetched_at=excluded.fetched_at""",
            (domain, text, now),
        )
    return text
