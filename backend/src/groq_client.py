"""Shared Groq client with multi-key rotation, pacing, and 429-aware retry queue."""

from __future__ import annotations

import itertools
import json
import os
import threading
import time
from typing import Any

from dotenv import dotenv_values
from groq import Groq

from .db import REPO_DIR

_LOCK = threading.Lock()
_KEY_CYCLE: itertools.cycle[str] | None = None
_LAST_CALL_TS: float = 0.0
_MIN_GAP_SECONDS: float = 0.6  # gentle pacing to avoid bursting free-tier RPM/TPM limits


def get_all_groq_keys() -> list[str]:
    keys: list[str] = []
    candidates = ("GROQ_API_KEY_1", "GROQ_API_KEY_2", "GROQ_API_KEY_3", "GROQ_API_KEY", "GROQ_KEY_1", "GROQ_KEY_2", "GROQ_KEY_3")
    for var in candidates:
        v = os.getenv(var, "").strip()
        if v and v not in keys:
            keys.append(v)
    for env_file in (REPO_DIR / ".env", REPO_DIR / "agent" / ".env", REPO_DIR / "mcp" / ".env"):
        if env_file.exists():
            vals = dotenv_values(env_file)
            for var in candidates:
                v = (vals.get(var) or "").strip()
                if v and v not in keys:
                    keys.append(v)
    return keys


def call_groq_json(prompt: str, *, max_tokens: int = 320, temperature: float = 0.1) -> tuple[dict[str, Any] | None, str]:
    """Call Groq across rotated keys with gentle pacing.

    Returns ``(parsed_json, status)`` where ``status`` is one of:
    - ``"ok"``
    - ``"no_key"``
    - ``"rate_limited"`` (caller should keep the item queued for retry!)
    - ``"error:<short>"``
    """
    global _KEY_CYCLE, _LAST_CALL_TS

    keys = get_all_groq_keys()
    if not keys:
        return None, "no_key"

    with _LOCK:
        if _KEY_CYCLE is None:
            _KEY_CYCLE = itertools.cycle(keys)
        now = time.monotonic()
        wait = _MIN_GAP_SECONDS - (now - _LAST_CALL_TS)
        if wait > 0:
            time.sleep(wait)
        _LAST_CALL_TS = time.monotonic()

    model = os.getenv("GROQ_CLASSIFIER_MODEL") or os.getenv("GROQ_MODEL") or "openai/gpt-oss-20b"
    tried = 0
    saw_429 = False
    last_err = ""
    while tried < len(keys):
        with _LOCK:
            key = next(_KEY_CYCLE)
        tried += 1
        try:
            client = Groq(api_key=key)
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": "Always respond with a single valid JSON object only."},
                    {"role": "user", "content": prompt},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
                response_format={"type": "json_object"},
            )
            raw = resp.choices[0].message.content or "{}"
            return json.loads(raw), "ok"
        except Exception as exc:
            msg = str(exc)
            last_err = msg[:100]
            if "429" in msg or "rate_limit" in msg.lower():
                saw_429 = True
                continue
            if "json" in msg.lower():
                # One non-strict retry without response_format
                try:
                    resp = client.chat.completions.create(
                        model=model,
                        messages=[{"role": "user", "content": prompt + "\nReturn ONLY raw JSON."}],
                        temperature=0.0,
                        max_tokens=max_tokens,
                    )
                    text = (resp.choices[0].message.content or "").strip()
                    start = text.find("{")
                    end = text.rfind("}")
                    if start != -1 and end > start:
                        return json.loads(text[start : end + 1]), "ok"
                except Exception:
                    pass
                continue
            break

    if saw_429:
        return None, "rate_limited"
    return None, f"error:{last_err}"
