"""Built-in persistent background scheduler for Facebook Groups + Remote Jobs.

Auto-runs the full unified pipeline shortly after FastAPI starts (Reddit is
intentionally ignored), persists all filtered & Groq-classified leads to
``workspace/.enrichment_contacts.sqlite3``, and repeats on interval.
"""

from __future__ import annotations

import threading
from typing import Any

from .db import now_iso


class SocialPoller:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.enabled: bool = False
        self.interval_seconds: int = 900  # 15 min
        self.last_run_at: str | None = None
        self.last_reddit_status: str = "skipped (ignored)"
        self.last_facebook_status: str = "idle"
        self.last_jobs_status: str = "idle"
        self.last_reddit_count: int = 0
        self.last_facebook_count: int = 0
        self.last_jobs_new: int = 0
        self.last_jobs_screened: int = 0
        self.last_pipeline_status: str = "idle"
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
            self._thread = threading.Thread(target=self._loop, name="unified-pipeline-scheduler", daemon=True)
            self._thread.start()
            return self.status()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self.enabled = False
            self._stop_event.set()
            return self.status()

    def run_once(self) -> dict[str, Any]:
        from .pipeline import run_unified_pipeline

        self.last_run_at = now_iso()
        self.runs += 1
        self.last_reddit_status = "skipped (ignored)"

        try:
            res = run_unified_pipeline(
                poll_jobs=True,
                screen_jobs=True,
                auto_draft=True,
                auto_draft_limit=10,
                include_reddit=False,
                include_facebook=True,
            )
            stages = res.get("stages") or {}
            poll = stages.get("poll_jobs") or {}
            scr = stages.get("screen_and_classify") or {}
            fb = stages.get("facebook") or {}

            self.last_pipeline_status = str(res.get("status") or "ok")
            self.last_jobs_new = int(poll.get("new_leads", 0))
            self.last_jobs_screened = int(scr.get("screened", 0))
            self.last_jobs_status = f"ok (+{self.last_jobs_new} new, {self.last_jobs_screened} screened)"

            if fb.get("error"):
                self.last_facebook_status = str(fb["error"])[:180]
            elif fb.get("skipped"):
                self.last_facebook_status = f"skipped ({fb['skipped']})"
            else:
                self.last_facebook_count = int(fb.get("fetched", 0))
                self.last_facebook_status = f"ok ({self.last_facebook_count} posts, {fb.get('groq_classified', 0)} Groq)"
        except Exception as exc:
            self.last_pipeline_status = "failed"
            self.last_facebook_status = f"error: {str(exc)[:140]}"
            self.last_jobs_status = f"error: {str(exc)[:140]}"

        return self.status()

    def _loop(self) -> None:
        # Short delay so HTTP server is immediately ready before auto-pipeline starts
        if self._stop_event.wait(2.0):
            return
        while not self._stop_event.is_set():
            if self.enabled:
                self.run_once()
            wait_for = self._backoff_seconds or self.interval_seconds
            self._stop_event.wait(wait_for)

    def status(self) -> dict[str, Any]:
        return {
            "running": bool(self.enabled and self._thread and self._thread.is_alive()),
            "interval_seconds": self.interval_seconds,
            "backoff_seconds": self._backoff_seconds,
            "runs": self.runs,
            "last_run_at": self.last_run_at,
            "pipeline_status": self.last_pipeline_status,
            "jobs": {
                "status": self.last_jobs_status,
                "last_new": self.last_jobs_new,
                "last_screened": self.last_jobs_screened,
            },
            "reddit": {
                "status": self.last_reddit_status,
                "last_count": 0,
            },
            "facebook": {
                "status": self.last_facebook_status,
                "last_count": self.last_facebook_count,
            },
        }


poller = SocialPoller()
