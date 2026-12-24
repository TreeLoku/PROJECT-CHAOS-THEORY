"""Claude as a provider, through the official SDK. No network access happens until a decision is asked for."""

import json
import random
import re
import threading
import time
from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Any, NamedTuple

import anthropic
import httpx2
from pydantic_core import PydanticUndefined

from ...config import Settings
from ..brief import Brief
from ..budget import call_cost
from ..prompts import ACTION_CLASSES, output_schema, system_prompt, user_prompt
from .base import Reply

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models that can hand a refused request to another model within the same call.
FALLBACK_MODELS = {
    "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-6", "claude-opus-5-5", "claude-opus-5",
    "claude-sonnet-5-6", "claude-sonnet-5-5",
}
NO_EFFORT_MODELS = {"claude-haiku-4-5"}
FIRST_WAIT, LONGEST_WAIT = 4.0, 60.0  # seconds between tries when the API is busy
NO_KEY = "no API key is set (CHAOS_ANTHROPIC_API_KEY)"
_NEVER_CONNECTED = (httpx2.ConnectError, httpx2.ConnectTimeout)
_KEY = re.compile(r"sk-ant-[\w-]+")


def connect(key: str, base_url: str, timeout: float) -> anthropic.Anthropic:
    """A client that uses this key and address and nothing it finds in the environment. The SDK also reads headers from
    there, which could swap the key for another program's."""

    def only_our_key(request: httpx2.Request) -> None:
        request.headers.pop("x-api-key", None)
        request.headers["authorization"] = f"Bearer {key}"

    return anthropic.Anthropic(
        api_key=key, base_url=base_url, timeout=timeout, max_retries=0,  # `_patiently` retries
        http_client=anthropic.DefaultHttpxClient(event_hooks={"request": [only_our_key]}),
    )


class ClaudeJson:
    """Asks Claude for one JSON object. Shared by every agent category; safe to use from several threads."""

    name = "anthropic"

    def __init__(self, settings: Settings, client: anthropic.Anthropic | None = None, sleep: Callable[[float], None] = time.sleep):
        self._base_url = settings.anthropic_base_url
        self._sleep, self._patience = sleep, settings.ai_retry_seconds
        secret = settings.anthropic_api_key
        self._key = (secret.get_secret_value().strip() if secret else "") or None
        self._timeout = settings.ai_timeout_seconds
        self._client = client
        self._lock = threading.Lock()
        self._without_format: set[str] = set()  # models that refused our schema

    def complete(
        self, system: Sequence[str], user: str, schema: dict[str, Any], *, model: str, effort: str, max_tokens: int
    ) -> Reply:
        """`system` goes from most to least shared; each part ends a cacheable prefix. Never raises."""
        started = time.monotonic()
        if self._key is None and self._client is None:
            # Said here, because the SDK would go looking for credentials that were meant for something else.
            return Reply(self.name, model, None, error=NO_KEY, retryable=False, sent=False)
        try:
            constrained = model not in self._without_format
            try:
                message = self._send(system, user, schema, constrained, model, effort, max_tokens)
            except anthropic.BadRequestError as error:
                if not (constrained and re.search(r"schema|output_config|grammar", str(error), re.IGNORECASE)):
                    raise
                # The schema itself was refused. The answer is validated here anyway, so ask without it.
                self._without_format.add(model)
                message = self._send(system, user, schema, False, model, effort, max_tokens)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError) as error:
            return self._failure(model, started, "not authorised or unknown model", error)
        except anthropic.RateLimitError as error:
            return self._failure(model, started, "rate limited", error)
        except anthropic.APITimeoutError as error:
            return self._failure(model, started, "timed out", error, self._abandoned(error, system, user, schema, max_tokens))
        except anthropic.APIStatusError as error:
            return self._failure(model, started, f"API error {error.status_code}", error)
        except anthropic.APIConnectionError as error:
            return self._failure(model, started, "no connection", error, self._abandoned(error, system, user, schema, max_tokens))
        except Exception as error:  # missing credentials raise plain errors, and a CEO must never stop the world
            return self._failure(model, started, "call failed", error)
        return self._read(message, model, started)

    def _send(
        self, system: Sequence[str], user: str, schema: dict[str, Any], constrained: bool, model: str, effort: str,
        max_tokens: int,
    ) -> Any:
        with self._lock:
            if self._client is None:
                assert self._key is not None
                self._client = connect(self._key, self._base_url, self._timeout)
        output_config: dict[str, Any] = {} if model in NO_EFFORT_MODELS else {"effort": effort}
        if constrained:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        else:
            user += "\n\nThe schema your JSON object must follow:\n" + json.dumps(schema, separators=(",", ":"))
        request: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "system": [{"type": "text", "text": part, "cache_control": {"type": "ephemeral"}} for part in system],
            "messages": [{"role": "user", "content": user}],
            "timeout": self._timeout,
        }
        if output_config:
            request["output_config"] = output_config
        client = self._client
        if model in FALLBACK_MODELS:
            return self._patiently(lambda: client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **request))
        return self._patiently(lambda: client.messages.create(**request))

    def _patiently(self, send: Callable[[], Any]) -> Any:
        """Tries again while the API is busy or unreachable, none of which is billed. Twelve CEOs asking at once easily pass
        the rate limit of a new account. A call that timed out is not repeated: it may have been billed."""
        waited, wait = 0.0, FIRST_WAIT
        while True:
            try:
                return send()
            except anthropic.APIStatusError as error:
                if error.status_code != 429 and error.status_code < 500:
                    raise
                pause = max(wait, _retry_after(error))
                if waited + pause > self._patience:
                    raise
            except anthropic.APIConnectionError as error:
                if not isinstance(error.__cause__, _NEVER_CONNECTED) or waited + wait > self._patience:
                    raise
                pause = wait
            self._sleep(pause * random.uniform(1.0, 1.2))  # spread, so that waiting CEOs do not all return at once
            waited, wait = waited + pause, min(2 * wait, LONGEST_WAIT)

    def _read(self, message: Any, model: str, started: float) -> Reply:
        used = _usage(message, model)
        error, data = None, None
        if message.stop_reason != "end_turn":
            category = getattr(getattr(message, "stop_details", None), "category", None)
            error = f"no usable answer: {message.stop_reason}" + (f" ({category})" if category else "")
        else:
            text = next((b.text for b in reversed(message.content) if b.type == "text"), "")
            data = _parse_object(text)
            if data is None:
                error = "the answer was not a JSON object"
        return Reply(
            provider=self.name, model=message.model or model, data=data, error=error,
            input_tokens=used.input, output_tokens=used.output, cache_read_tokens=used.cache_read,
            cache_write_tokens=used.cache_write, cost_usd=used.cost, latency_ms=_since(started),
        )

    def _abandoned(self, error: Exception, system: Sequence[str], user: str, schema: dict[str, Any], max_tokens: int) -> tuple[int, int]:
        """Tokens to assume for a call whose answer never arrived. It may still be billed, so the worst case counts.
        A connection that was never made cost nothing."""
        if isinstance(error.__cause__, _NEVER_CONNECTED):
            return 0, 0
        characters = sum(map(len, system)) + len(user) + len(json.dumps(schema))
        return characters // 2, max_tokens

    def _failure(self, model: str, started: float, reason: str, error: Exception, assumed: tuple[int, int] = (0, 0)) -> Reply:
        # What waiting can fix has been retried already.
        tokens_in, tokens_out = assumed
        return Reply(
            input_tokens=tokens_in, output_tokens=tokens_out,
            cost_usd=call_cost(model, input_tokens=0, cache_write=tokens_in, output_tokens=tokens_out),
            usage_estimated=tokens_in > 0, provider=self.name, model=model, data=None, error=self.scrub(f"{reason}: {error}"), retryable=False,
            latency_ms=_since(started),
        )

    def scrub(self, text: str) -> str:
        if self._key:
            text = text.replace(self._key, "[key]")
        return " ".join(_KEY.sub("[key]", text).split())[:300]


class ClaudeCeoProvider:
    name = "anthropic"

    def __init__(self, settings: Settings, claude: ClaudeJson | None = None):
        self._settings = settings
        self._claude = claude or ClaudeJson(settings)

    def decide(self, brief: Brief, feedback: str | None = None) -> Reply:
        settings = self._settings
        reply = self._claude.complete(
            system_prompt(brief.persona), user_prompt(brief, feedback), output_schema(),
            model=settings.ceo_model, effort=settings.ceo_effort, max_tokens=settings.ai_max_output_tokens,
        )
        if reply.data and isinstance(actions := reply.data.get("actions"), list):
            reply.data["actions"] = [_without_nulls(a) for a in actions]
        return reply


def _without_nulls(action: Any) -> Any:
    """The schema makes Claude name every field, with null for "leave it out". Only optional fields are dropped."""
    model = ACTION_CLASSES.get(str(action.get("type"))) if isinstance(action, dict) else None
    if model is None:
        return action
    optional = {name for name, field in model.model_fields.items() if field.default is not PydanticUndefined}
    return {k: v for k, v in action.items() if not (v is None and k in optional)}


class _Used(NamedTuple):
    input: int
    output: int
    cache_read: int
    cache_write: int
    cost: Decimal


def _usage(message: Any, model: str) -> _Used:
    """Totals over every model that ran: a refusal fallback bills each at its own rate."""
    usage = message.usage
    runs = [r for r in getattr(usage, "iterations", None) or [] if hasattr(r, "input_tokens")] or [usage]
    tokens_in, tokens_out, cache_read, cache_write, cost = 0, 0, 0, 0, Decimal(0)
    for run in runs:
        read, write = run.cache_read_input_tokens or 0, run.cache_creation_input_tokens or 0
        tokens_in += run.input_tokens + read + write
        tokens_out += run.output_tokens
        cache_read, cache_write = cache_read + read, cache_write + write
        cost += call_cost(
            getattr(run, "model", None) or message.model or model, input_tokens=run.input_tokens,
            output_tokens=run.output_tokens, cache_read=read, cache_write=write,
        )
    return _Used(tokens_in, tokens_out, cache_read, cache_write, cost)


def _parse_object(text: str) -> dict[str, Any] | None:
    start, end = text.find("{"), text.rfind("}")
    if start < 0:
        return None
    try:
        data = json.loads(text[start : end + 1], parse_constant=lambda _: None)
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _retry_after(error: anthropic.APIStatusError) -> float:
    try:
        return max(0.0, float(error.response.headers.get("retry-after", 0)))
    except ValueError:
        return 0.0


def _since(started: float) -> int:
    return int((time.monotonic() - started) * 1000)
