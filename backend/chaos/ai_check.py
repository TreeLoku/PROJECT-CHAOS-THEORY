"""`chaos ai-check`: does the real AI work here, and what does it cost?

Runs a few days of a separate, small test world with real requests, under a spending cap, and prints what came back.
The live world is not touched. The API key is never printed.
"""

import os
import sys
import time
from collections import Counter
from decimal import Decimal

import anthropic
from sqlalchemy import func, select

from .agents.budget import PRICES, call_cost
from .agents.providers.claude import ClaudeJson
from .config import Settings, get_settings
from .db import transaction
from .models import Agent, AgentDecision, AgentMemory, AiCall, Ceo, Company, DecisionAction

TOKENS_FOR_ALL = 5_000_000  # the test is limited by money, not by the daily token budget


def _configure(max_cost: float, model: str | None) -> Settings:
    os.environ.update({
        "CHAOS_AI_PROVIDER": "anthropic", "CHAOS_AI_NEWS": "false", "CHAOS_CEO_THINK_EVERY_DAYS": "1", "CHAOS_AI_FALLBACK": "mock",
        "CHAOS_AI_TOTAL_COST_BUDGET_USD": str(max_cost), "CHAOS_AI_DAILY_TOKEN_BUDGET": str(TOKENS_FOR_ALL),
    })
    if model:
        os.environ["CHAOS_CEO_MODEL"] = model
    get_settings.cache_clear()
    return get_settings()


def _reachable(settings: Settings) -> str | None:
    """What stands in the way of real requests, or None. Looking up a model is free."""
    secret = settings.anthropic_api_key
    key = secret.get_secret_value().strip() if secret else ""
    if not key:
        return "No API key is set. Put CHAOS_ANTHROPIC_API_KEY in .env. A real AI test cannot be done without it."
    try:
        anthropic.Anthropic(api_key=key, base_url=settings.anthropic_base_url, timeout=30, max_retries=2).models.retrieve(settings.ceo_model)
    except anthropic.AuthenticationError:
        return "The API key was refused. Check that it was copied completely and is still active."
    except anthropic.NotFoundError:
        return f"This key has no access to the model {settings.ceo_model}."
    except Exception as error:
        return ClaudeJson(settings).scrub(f"The API could not be reached: {type(error).__name__}: {error}")
    return None


def ai_check(days: int, max_cost: float, model: str | None) -> bool:
    from .ledger.service import reconcile
    from .worker.runner import run_next_tick
    from .world.genesis import create_world

    settings = _configure(max_cost, model)
    print(f"Real AI check: model {settings.ceo_model}, effort {settings.ceo_effort}, {days} virtual day(s), at most ${max_cost:.2f}\n")
    if problem := _reachable(settings):
        print(f"NOT TESTED. {problem}\nNo AI request was made and nothing was spent.")
        return False
    print("The key works and the model is available. Asking the CEOs; this takes a few minutes.", flush=True)
    with transaction() as session:
        world = create_world(session, name="Real AI check", seed=settings.world_seed, population=200)
        world.status = "archived"
        world_id = world.id
    started, ticks_ok = time.monotonic(), True
    for tick in range(days * 24):
        if not run_next_tick(world_id, allow_archived=True):
            ticks_ok = False
            print(f"The simulation stopped at tick {tick + 1}; see the log.")
            break
    print(f"Done in {time.monotonic() - started:.0f} s.\n")
    with transaction() as session:
        genuine = _report(session, world_id, settings)
        problems = reconcile(session, world_id)
    print(f"Books: {'reconciled, every euro accounted for' if not problems else problems[:5]}")
    passed = genuine == 12 and ticks_ok and not problems
    print(f"\n{'PASSED' if passed else 'NOT PASSED'}: {genuine} of 12 CEOs made at least one decision with a genuine AI request.")
    return passed


def _report(session, world_id: int, settings: Settings) -> int:  # type: ignore[no-untyped-def]
    names = dict(session.execute(select(Agent.id, Ceo.name).join(Ceo, Ceo.id == Agent.ceo_id).where(Agent.world_id == world_id)).tuples().all())
    calls = list(session.scalars(select(AiCall).where(AiCall.world_id == world_id, AiCall.provider != "mock").order_by(AiCall.id)))
    decisions = list(session.scalars(select(AgentDecision).where(AgentDecision.world_id == world_id).order_by(AgentDecision.day, AgentDecision.agent_id)))
    results: dict[int, Counter[str]] = {d.id: Counter() for d in decisions}
    for decision_id, status in session.execute(select(DecisionAction.decision_id, DecisionAction.status).where(DecisionAction.decision_id.in_(results))):
        results[decision_id][status] += 1
    print(f"{'day':>3}  {'CEO':<10} {'source':<9} {'tokens in':>9} {'cached':>7} {'out':>6} {'cost':>8} {'seconds':>7}  actions")
    for d in decisions:
        own = [c for c in calls if c.agent_id == d.agent_id and c.day == d.day and not c.usage_estimated]
        done = ", ".join(f"{n} {status}" for status, n in sorted(results[d.id].items())) or "none"
        print(
            f"{d.day:>3}  {names[d.agent_id]:<10} {d.source:<9} {sum(c.input_tokens for c in own):>9,} {sum(c.cache_read_tokens for c in own):>7,} "
            f"{sum(c.output_tokens for c in own):>6,} {'$' + format(sum((c.cost_usd for c in own), Decimal(0)), '.4f'):>8} "
            f"{sum(c.latency_ms for c in own) / 1000:>7.1f}  {d.decision_type}: {done}"
        )

    print("\nHow different are they? All twelve started on day 1 with the same money and the same public information.")
    for company, ceo in session.execute(select(Company, Ceo).join(Ceo, Ceo.id == Company.ceo_id).where(Company.world_id == world_id).order_by(Ceo.id)):
        first = next((d for d in decisions if d.company_id == company.id), None)
        why = f" [{first.source}] {first.reasoning_summary[:170]}" if first else ""
        print(f"- {ceo.name} ({ceo.archetype}): {company.name}.{why}")

    memories = dict(session.execute(
        select(AgentMemory.agent_id, func.count()).where(AgentMemory.agent_id.in_(names)).group_by(AgentMemory.agent_id)).tuples().all())
    print(f"\nMemory: {sum(1 for n in memories.values() if n)} of 12 CEOs stored their own memories, {sum(memories.values())} in total.")

    measured = [c for c in calls if not c.usage_estimated]
    assumed = [c for c in calls if c.usage_estimated]
    failed = [c for c in calls if not c.ok]
    cost = sum((c.cost_usd for c in measured), Decimal(0))
    print(f"\nRequests: {len(calls)}, of which {len(failed)} failed or gave an unusable answer.")
    for text, n in Counter(c.error or "unknown" for c in failed).most_common(5):
        print(f"  {n}x {text}")
    print(f"Model that answered: {', '.join(sorted({c.model for c in calls if c.ok})) or 'none'}")
    print(
        f"Tokens reported by the API: {sum(c.input_tokens for c in measured):,} in (of which {sum(c.cache_read_tokens for c in measured):,} "
        f"read from cache), {sum(c.output_tokens for c in measured):,} out"
    )
    print(f"Cost at list prices: ${cost:.4f}")
    if assumed:
        print(f"Not included: {len(assumed)} call(s) without a reported usage, at most ${sum((c.cost_usd for c in assumed), Decimal(0)):.4f}")
    _project([c for c in measured if c.ok], settings)
    return len({d.agent_id for d in decisions if d.source == "ai"})


def _project(calls: list[AiCall], settings: Settings) -> None:
    if not calls:
        return
    print("\nWhat 12 CEOs would cost with this many tokens per decision (estimate; reports grow as companies grow):")
    n = Decimal(len(calls))
    for model in dict.fromkeys((settings.ceo_model, "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5")):
        if model not in PRICES:
            continue
        total = sum((
            call_cost(model, input_tokens=c.input_tokens - c.cache_read_tokens - c.cache_write_tokens, output_tokens=c.output_tokens,
                      cache_read=c.cache_read_tokens, cache_write=c.cache_write_tokens) for c in calls), Decimal(0))
        day = total / n * 12
        print(f"  {model:<20} ${day:.3f} per virtual day, ${day * 60:.2f} per real day at normal speed (60 virtual days)")


def run(days: int, max_cost: float, model: str | None) -> None:
    sys.exit(0 if ai_check(days, max_cost, model) else 1)
