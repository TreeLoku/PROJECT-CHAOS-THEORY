"""What AI calls cost, and whether there is budget left for another one."""

import re
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import AiCall
from ..sanitize import clean_text
from .providers.base import Reply

MILLION = Decimal(1_000_000)
MICRO = Decimal("0.000001")


@dataclass(frozen=True, slots=True)
class Price:
    """US dollars per million tokens. Cache writes are the five-minute kind."""

    input: Decimal
    output: Decimal
    cache_read: Decimal

    @property
    def cache_write(self) -> Decimal:
        return self.input * Decimal("1.25")


def _price(input_: str, output: str, cache_read: str) -> Price:
    return Price(Decimal(input_), Decimal(output), Decimal(cache_read))


# List prices of December 2026. An unknown model is billed at the highest rate, so a budget is never overrun by surprise.
PRICES = {
    "claude-fable-5-2": _price("8", "40", "0.20"),
    "claude-mythos-5-2": _price("8", "40", "0.20"),
    "claude-fable-5-1": _price("10", "50", "0.25"),
    "claude-mythos-5-1": _price("10", "50", "0.25"),
    "claude-fable-5": _price("10", "50", "1"),
    "claude-opus-5-6": _price("4", "20", "0.20"),
    "claude-opus-5-5": _price("4", "20", "0.20"),
    "claude-opus-5": _price("5", "25", "0.50"),
    "claude-opus-4-8": _price("5", "25", "0.50"),
    "claude-opus-4-7": _price("5", "25", "0.50"),
    "claude-opus-4-6": _price("5", "25", "0.50"),
    "claude-sonnet-5-6": _price("2", "10", "0.10"),
    "claude-sonnet-5-5": _price("2", "10", "0.10"),
    "claude-sonnet-5": _price("2", "10", "0.20"),
    "claude-sonnet-4-6": _price("3", "15", "0.30"),
    "claude-haiku-5-5": _price("0.10", "0.50", "0.01"),
    "claude-haiku-4-5": _price("1", "5", "0.10"),
}
HAIKU_LONG_PROMPT = _price("0.50", "2.50", "0.05")  # Claude Haiku 5.5 above 100,000 input tokens
UNKNOWN_MODEL = _price("10", "50", "1")


def call_cost(model: str, *, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0) -> Decimal:
    """`input_tokens` is the uncached part, as the API reports it."""
    model = re.sub(r"-\d{8}$", "", model)  # a dated snapshot costs the same as its alias
    price = PRICES.get(model, UNKNOWN_MODEL)
    if model == "claude-haiku-5-5" and input_tokens + cache_read + cache_write > 100_000:
        price = HAIKU_LONG_PROMPT
    total = (
        price.input * input_tokens + price.output * output_tokens
        + price.cache_read * cache_read + price.cache_write * cache_write
    )
    return (total / MILLION).quantize(MICRO)


@dataclass(frozen=True, slots=True)
class Reservation:
    """The most a call can use: held back for calls in flight, whose real usage is not known yet."""

    tokens: int = 0
    cost_usd: Decimal = Decimal(0)



def worst_case(model: str, prompt_characters: int, max_output_tokens: int) -> Reservation:
    """Upper estimate for one call. Compact JSON runs at well over two characters per token."""
    prompt = prompt_characters // 2
    return Reservation(
        prompt + max_output_tokens, call_cost(model, input_tokens=0, cache_write=prompt, output_tokens=max_output_tokens)
    )


def within_budget(
    session: Session, world_id: int, day: int, settings: Settings, reserved: Reservation | None = None
) -> bool:
    """Whether the tokens used on this virtual day and the lifetime cost of the world, plus `reserved`, fit."""
    reserved = reserved or Reservation()
    cost = session.scalar(select(func.coalesce(func.sum(AiCall.cost_usd), 0)).where(AiCall.world_id == world_id))
    tokens = session.scalar(
        select(func.coalesce(func.sum(AiCall.input_tokens + AiCall.output_tokens), 0)).where(
            AiCall.world_id == world_id, AiCall.day == day
        )
    )
    return (
        int(tokens or 0) + reserved.tokens <= settings.ai_daily_token_budget
        and Decimal(cost or 0) + reserved.cost_usd <= Decimal(str(settings.ai_total_cost_budget_usd))
    )


# --- the books of AI use ---------------------------------------------------------------------------------------

UNFINISHED = "unfinished: no answer has been recorded for this request"


def book(session: Session, world_id: int, agent_id: int | None, day: int, category: str, provider: str, model: str, most: Reservation) -> int:
    """Enter a request before it is sent, at the most it can cost. If the process dies before the answer, this stays: the
    request may have been billed, and a worker that keeps crashing must not spend without limit."""
    row = AiCall(
        world_id=world_id, agent_id=agent_id, day=day, category=category, provider=provider, model=model[:120], ok=False,
        error=UNFINISHED, input_tokens=most.tokens, output_tokens=0, cost_usd=most.cost_usd, usage_estimated=True,
    )
    session.add(row)
    session.flush()
    return row.id


def settle(session: Session, call_id: int, reply: Reply, problem: str) -> None:
    """Replace the entry by what really happened."""
    row = session.get_one(AiCall, call_id)
    if not reply.sent:
        session.delete(row)
        return
    row.provider, row.model, row.ok, row.error = reply.provider, reply.model[:120], not problem, clean_text(problem, 600) or None
    row.input_tokens, row.output_tokens, row.cost_usd = reply.input_tokens, reply.output_tokens, reply.cost_usd
    row.cache_read_tokens, row.cache_write_tokens = reply.cache_read_tokens, reply.cache_write_tokens
    row.usage_estimated, row.latency_ms = reply.usage_estimated, reply.latency_ms
