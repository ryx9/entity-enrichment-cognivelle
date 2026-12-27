import asyncio
import json
import logging
import math
import os
import random
import re
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic
from typing import Literal, TypeVar

from groq import APIConnectionError, APIStatusError, AsyncGroq
from pydantic import BaseModel, ValidationError

from outreach_core.db import record_api_usage
from outreach_core.models import GroqConfig

logger = logging.getLogger(__name__)
Result = TypeVar("Result", bound=BaseModel)
Tier = Literal["small", "large"]
MINUTE = 60.0
MAX_ATTEMPTS = 4
CHAT_FRAMING_ALLOWANCE = 128


class GroqPoolError(RuntimeError):
    pass


class GroqOutputError(GroqPoolError):
    pass


def structured_instructions(result_type: type[BaseModel], instructions: str) -> str:
    schema = json.dumps(result_type.model_json_schema(), separators=(",", ":"))
    return f"{instructions}\nReturn a JSON object matching this schema:\n{schema}"


def context_capacity(
    config: GroqConfig, result_type: type[BaseModel], instructions: str,
) -> int:
    fixed = len(structured_instructions(result_type, instructions).encode()) + CHAT_FRAMING_ALLOWANCE
    if config.max_input_tokens < fixed:
        raise GroqPoolError("Groq instructions and JSON schema exceed the input budget")
    return config.max_input_tokens - fixed


@dataclass
class Key:
    id: str
    client: AsyncGroq = field(repr=False)
    cooldown_until: float = 0
    requests: deque[float] = field(default_factory=deque)
    failures: int = 0
    disabled: bool = False


def load_keys(environment: Mapping[str, str]) -> dict[str, str]:
    names = sorted(
        (name for name in environment if re.fullmatch(r"GROQ_KEY_[1-9][0-9]*", name)),
        key=lambda name: int(name.removeprefix("GROQ_KEY_")),
    )
    keys: dict[str, str] = {}
    seen: set[str] = set()
    for name in names:
        secret = environment[name].strip()
        if secret and secret not in seen:
            keys[name] = secret
            seen.add(secret)
    return keys


def retry_delay(error: APIStatusError, fallback: float) -> float:
    try:
        seconds = float(error.response.headers.get("retry-after", ""))
    except ValueError:
        return fallback
    return seconds if math.isfinite(seconds) and seconds >= 0 else fallback


class GroqPool:
    """One shared async pool per run, using keys from one Groq organization."""

    def __init__(
        self,
        config: GroqConfig,
        database: Path,
        *,
        environment: Mapping[str, str] | None = None,
        client_factory: Callable[..., AsyncGroq] = AsyncGroq,
        clock: Callable[[], float] = monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        secrets = load_keys(os.environ if environment is None else environment)
        if not secrets:
            raise GroqPoolError("Set at least one GROQ_KEY_<number> in the environment")
        self.config = config
        self.database = database
        self.keys = [
            Key(name, client_factory(api_key=secret, timeout=30.0, max_retries=0))
            for name, secret in secrets.items()
        ]
        self.clock = clock
        self.sleep = sleep
        self.slots = asyncio.Semaphore(2)
        self.cursor = 0
        self.cooldown_until = 0.0
        self.in_flight = 0
        self.completed: deque[tuple[float, int]] = deque()
        self.changed = asyncio.Event()

    async def __aenter__(self) -> "GroqPool":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await asyncio.gather(*(key.client.close() for key in self.keys))

    def _select_key(self, now: float) -> Key | None:
        for offset in range(len(self.keys)):
            index = (self.cursor + offset) % len(self.keys)
            key = self.keys[index]
            if not key.disabled and key.cooldown_until <= now:
                self.cursor = (index + 1) % len(self.keys)
                while key.requests and key.requests[0] <= now - MINUTE:
                    key.requests.popleft()
                key.requests.append(now)
                return key
        return None

    async def _reserve(self, tokens: int) -> Key:
        # The check and reservation share one event loop and contain no await.
        while True:
            now = self.clock()
            active = [key for key in self.keys if not key.disabled]
            if not active:
                raise GroqPoolError("No authenticated Groq keys remain")
            ready_at = max(self.cooldown_until, min(key.cooldown_until for key in active))
            if ready_at > now:
                await self.sleep(ready_at - now)
                continue
            while self.completed and self.completed[0][0] <= now - MINUTE:
                self.completed.popleft()
            used = self.in_flight + sum(count for _, count in self.completed)
            if used + tokens <= self.config.tokens_per_minute:
                key = self._select_key(now)
                assert key is not None
                self.in_flight += tokens
                return key
            if self.completed:
                await self.sleep(self.completed[0][0] + MINUTE - now)
            else:
                await self.changed.wait()

    def _settle(self, reserved: int, charged: int) -> None:
        self.in_flight -= reserved
        self.completed.append((self.clock(), charged))
        self.changed.set()
        self.changed = asyncio.Event()

    async def complete(
        self,
        result_type: type[Result],
        *,
        tier: Tier,
        instructions: str,
        context: str,
        truncate_context: bool = True,
    ) -> Result:
        model, cap = (
            (self.config.small_model, self.config.small_max_completion_tokens)
            if tier == "small"
            else (self.config.large_model, self.config.large_max_completion_tokens)
        )
        system = structured_instructions(result_type, instructions)
        available = context_capacity(self.config, result_type, instructions)
        fixed = self.config.max_input_tokens - available
        if not truncate_context and len(context.encode()) > available:
            raise GroqPoolError("Groq request context exceeds the input budget")
        # UTF-8 bytes conservatively bound the GPT-OSS byte-level tokenizer.
        body = context.encode()[:available].decode(errors="ignore")
        reserved = fixed + len(body.encode()) + cap
        response_format = {"type": "json_object"}
        if (
            model in {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}
            and result_type.model_config.get("extra") == "forbid"
        ):
            response_format = {
                "type": "json_schema",
                "json_schema": {
                    "name": result_type.__name__, "strict": True,
                    "schema": result_type.model_json_schema(),
                },
            }
        parse_failed = False
        for attempt in range(MAX_ATTEMPTS):
            async with self.slots:
                key = await self._reserve(reserved)
                tokens = 0
                charged = reserved
                status = "interrupted"
                delay = 0.0
                try:
                    response = await key.client.chat.completions.create(
                        model=model,
                        messages=[
                            {"role": "system", "content": system},
                            {"role": "user", "content": body},
                        ],
                        response_format=response_format,
                        max_completion_tokens=cap,
                        reasoning_effort="low",
                    )
                    if response.usage is not None:
                        tokens = charged = response.usage.total_tokens
                    content = response.choices[0].message.content if response.choices else None
                    result = result_type.model_validate_json(content or "")
                except ValidationError:
                    status = "invalid_json"
                    if parse_failed:
                        raise GroqOutputError("Groq returned invalid structured output twice") from None
                    parse_failed = True
                except APIStatusError as error:
                    status = str(error.status_code)
                    if error.status_code == 401:
                        charged = 0
                    delay = self._handle_status(key, error, attempt)
                except APIConnectionError:
                    key.failures += 1
                    status = "connection_error"
                    delay = self._backoff(attempt)
                else:
                    status = "ok"
                    key.failures = 0
                    return result
                finally:
                    self._settle(reserved, charged)
                    log = logger.info if status == "ok" else logger.warning
                    log("Groq attempt key=%s status=%s tokens=%d", key.id, status, tokens)
                    await asyncio.to_thread(record_api_usage, self.database, key.id, tokens, status)
            if delay and attempt + 1 < MAX_ATTEMPTS:
                await self.sleep(delay)
        raise GroqPoolError(f"Groq failed after {MAX_ATTEMPTS} attempts (last status: {status})")

    def _handle_status(self, key: Key, error: APIStatusError, attempt: int) -> float:
        status = error.status_code
        key.failures += 1
        if status == 401:
            key.disabled = True
            logger.error("Disabled Groq key %s after authentication failure", key.id)
            return 0
        if status == 429:
            deadline = self.clock() + retry_delay(error, self._backoff(attempt))
            key.cooldown_until = max(key.cooldown_until, deadline)
            # Limits are organization-wide. Wait before using any configured key.
            self.cooldown_until = max(self.cooldown_until, key.cooldown_until)
            return 0
        if status in (408, 409) or status >= 500:
            return self._backoff(attempt)
        raise GroqPoolError(f"Groq rejected the request (HTTP {status})") from None

    @staticmethod
    def _backoff(attempt: int) -> float:
        return 2**attempt + random.uniform(0, 0.25)
