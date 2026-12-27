"""Built-in persistent background poller for Reddit & Facebook discovery.

Runs quietly inside the FastAPI process (no fragile external cron needed) so
social leads keep flowing into the unified SQLite DB while the app is running.
Respects Reddit rate limits (429 backoff) and skips Facebook gracefully when no
search router key is configured.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from .db import now_iso
from .services import get_env_readiness
from .settings import get_workspace_settings
from .social_search import search_facebook_live, search_reddit_live


class SocialPoller:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.enabled: bool = False
        self.interval_seconds: int = 900  # 15 min conservative default
        self.last_run_at: str | None = None
        self.last_reddit_status: str = "idle"
        self.last_facebook_status: str = "idle"
        self.last_reddit_count: int = 0
        self.last_facebook_count: int = 0
        self.runs: int = 0
        self._backoff_seconds: int = 0

    def start(self, interval_seconds: int | None = None) -> dict[str, Any]:
        with self._lock:
            if interval_seconds is not None:
                self.interval_seconds = max(120, min(7200, int(interval_seconds)))
            if self._thread and self._thread.is_alive():
                self.enabled = True
                return self.status()
            self._stop_event.clear()
            self.enabled = True
            self._thread = threading.Thread(target=self._loop, name="social-poller", daemon=True)
            self._thread.start()
            return self.status()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self.enabled = False
            self._stop_event.set()
            return self.status()

    def run_once(self) -> dict[str, Any]:
        settings = get_workspace_settings()
        readiness = get_env_readiness()
        self.last_run_at = now_iso()
        self.runs += 1

        # 1. Reddit live RSS + keyword filter + Groq classification
        try:
            rd = search_reddit_live(
                subreddits=settings.get("reddit_subreddits"),
                keywords=settings.get("reddit_keywords"),
                limit=15,
                save=True,
            )
            if rd.get("error"):
                self.last_reddit_status = str(rd["error"])[:180]
                if "429" in self.last_reddit_status:
                    self._backoff_seconds = min(3600, max(600, self._backoff_seconds * 2 or 600))
                else:
                    self._backoff_seconds = 0
            else:
                self.last_reddit_count = int(rd.get("count", 0))
                self.last_reddit_status = f"ok ({self.last_reddit_count} posts, {rd.get('groq_classified', 0)} Groq)"
                self._backoff_seconds = 0
        except Exception as exc:
            self.last_reddit_status = f"error: {str(exc)[:140]}"

        # 2. Facebook live search (only if search router key is configured)
        if readiness.get("search_router"):
            queries = settings.get("facebook_queries") or []
            if queries:
                try:
                    fb = search_facebook_live(
                        query=queries[self.runs % len(queries)],
                        keywords=settings.get("reddit_keywords"),
                        max_results=8,
                        save=True,
                    )
                    if fb.get("error"):
                        self.last_facebook_status = str(fb["error"])[:180]
                    else:
                        self.last_facebook_count = int(fb.get("count", 0))
                        self.last_facebook_status = f"ok ({self.last_facebook_count} posts, {fb.get('groq_classified', 0)} Groq)"
                except Exception as exc:
                    self.last_facebook_status = f"error: {str(exc)[:140]}"
            else:
                self.last_facebook_status = "skipped (no saved Facebook queries)"
        else:
            self.last_facebook_status = "waiting for EXA/FIRECRAWL/TAVILY key in mcp/.env"

        return self.status()

    def _loop(self) -> None:
        # Initial slight delay so server startup stays instantaneous
        if self._stop_event.wait(3.0):
            return
        while not self._stop_event.is_set():
            if self.enabled:
                self.run_once()
            wait_for = self._backoff_seconds or self.interval_seconds
            self._stop_event.wait(wait_for)

    def status(self) -> dict[str, Any]:
        import shutil
        return {
            "running": bool(self.enabled and self._thread and self._thread.is_alive()),
            "interval_seconds": self.interval_seconds,
            "backoff_seconds": self._backoff_seconds,
            "runs": self.runs,
            "last_run_at": self.last_run_at,
            "rdt_installed": bool(shutil.which("rdt")),
            "reddit": {
                "status": self.last_reddit_status,
                "last_count": self.last_reddit_count,
            },
            "facebook": {
                "status": self.last_facebook_status,
                "last_count": self.last_facebook_count,
            },
        }


poller = SocialPoller()
