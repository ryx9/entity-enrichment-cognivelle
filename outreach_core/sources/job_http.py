import json
import logging
from random import uniform
from time import sleep
from typing import Any

import httpx

logger = logging.getLogger(__name__)
USER_AGENT = "OutreachAgent/0.1"
MAX_BYTES = 16 * 1024 * 1024


class SourceError(RuntimeError):
    pass


class JobHTTP:
    def __init__(self, client: httpx.Client) -> None:
        self.client = client

    def request(
        self, source: str, url: str, *, method: str = "GET", retry: bool = True, **kwargs: Any,
    ) -> bytes:
        attempts = 3 if retry else 1
        for attempt in range(attempts):
            delay = 2**attempt + uniform(0, 0.5)
            try:
                with self.client.stream(
                    method, url, timeout=15, follow_redirects=False, **kwargs
                ) as response:
                    if response.is_success:
                        content = bytearray()
                        for chunk in response.iter_bytes():
                            content.extend(chunk)
                            if len(content) > MAX_BYTES:
                                raise SourceError(f"{source} response exceeds the size limit")
                        logger.info("Job source %s returned HTTP %d", source, response.status_code)
                        return bytes(content)
                    code = response.status_code
                    problem = f"HTTP {code}"
                    transient = code in (408, 429) or code >= 500
                    if code == 429:
                        header = response.headers.get("Retry-After", "")
                        # Defer a long or date-based cooldown to the next run.
                        if header.isdecimal() and len(header) <= 2 and int(header) <= 30:
                            delay = max(delay, int(header))
                        elif header:
                            transient = False
            except httpx.RequestError:
                problem, transient = "connection failure", True
            logger.warning("Job source %s failed (%s), attempt %d", source, problem, attempt + 1)
            if not transient or attempt + 1 == attempts:
                raise SourceError(f"{source} fetch failed ({problem})") from None
            sleep(delay)
        raise AssertionError("Source retry loop exhausted")


def decode_json(content: bytes) -> Any:
    try:
        return json.loads(content)
    except ValueError:
        raise SourceError("Source returned invalid JSON") from None
