"""Asks every CEO for today's decision and stores it. Step 7 of the daily cycle.

Runs outside the tick transaction, because a model can take minutes. Every CEO is independent: read the brief in one
short transaction, think without holding any connection, store the answer in another. A decision exists once per CEO
per day (unique key), so calling `gather_decisions` again after a crash only asks the CEOs that have not answered.

An answer is untrusted. It has to fit the decision schema, it is reduced to plain bounded data before it is stored,
and it is only ever a request to the engine. When the configured provider fails, is refused or runs out of budget,
the offline strategist decides instead, and if even that fails the company holds course for the day.
"""

import json
import logging
import math
import threading
import time
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from decimal import Decimal
from typing import Any

from pydantic import ValidationError
from sqlalchemy import exists, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import transaction
from ..models import Agent, AgentDecision, AiCall, Ceo, Company, CompanyReport, DecisionAction, World, utcnow
from ..sanitize import clean_text
from .brief import Brief, Persona
from .budget import book, settle, within_budget, worst_case
from .memory import recent_decisions, retrieve
from .prompts import output_schema, system_prompt, user_prompt
from .providers.base import CeoProvider, Reply
from .providers.claude import ClaudeCeoProvider
from .providers.mock import MockCeoProvider
from .realnames import neutral
from .schemas import CeoDecision, parse_action

log = logging.getLogger(__name__)
LIVE = ("active", "distressed")
MAX_TEXT, MAX_ITEMS, MAX_DEPTH = 600, 20, 4
HOLD = {
    "decision_type": "hold", "reasoning_summary": "No usable decision today, so the company holds course.", "actions": [],
    "expected_outcome": "", "risk_assessment": "low",
}


# --- making answers safe -------------------------------------------------------------------------------------


def storable(value: Any, depth: int = 0) -> Any:
    """Agent output as bounded, plain JSON that PostgreSQL accepts. Whether it means anything is checked elsewhere."""
    if isinstance(value, str):
        return clean_text(value[: 4 * MAX_TEXT], MAX_TEXT)
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value if abs(value) < 2**63 else None
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if depth >= MAX_DEPTH:
        return None
    if isinstance(value, dict):
        return {clean_text(str(k), 60): storable(v, depth + 1) for k, v in list(value.items())[:MAX_ITEMS]}
    if isinstance(value, list | tuple):
        return [storable(v, depth + 1) for v in value[:MAX_ITEMS]]
    return clean_text(str(value), MAX_TEXT)


def check(data: Any, report: Mapping[str, Any] | None = None) -> tuple[CeoDecision | None, str]:
    """Returns (decision, "") or (None, what is wrong with it). One bad action among good ones is left to the engine,
    which rejects it alone; an answer without a single usable action is refused as a whole."""
    try:
        decision = CeoDecision.model_validate(neutral(storable(data), report or {}))
    except ValidationError as error:
        problems = [f"{'.'.join(map(str, e['loc'])) or 'decision'}: {e['msg']}" for e in error.errors(include_url=False, include_input=False)]
        return None, "; ".join(problems[:5])
    reasons = [parse_action(action)[1] for action in decision.actions]
    if reasons and all(reasons):
        return None, "; ".join(f"action {i}: {r}" for i, r in enumerate(reasons, 1))[:900]
    return decision, ""


# --- asking --------------------------------------------------------------------------------------------------


class _Budget:
    """Lets a request through when it fits the budget, with every running request counted at its worst case. When only those
    stand in the way, a new one waits for one to finish, since most use far less than their worst case."""

    def __init__(self, settings: Settings, world_id: int, day: int, provider: str):
        self._settings, self._world_id, self._day, self._provider = settings, world_id, day, provider
        self._changed = threading.Condition()
        self._running = 0

    @contextmanager
    def reserve(self, brief: Brief, agent_id: int) -> Iterator[int | None]:
        """Yields the entry in ai_calls that the caller must settle, or None when the request may not be made."""
        model = self._settings.ceo_model
        characters = sum(map(len, system_prompt(brief.persona))) + len(user_prompt(brief)) + len(json.dumps(output_schema()))
        most = worst_case(model, characters, self._settings.ai_max_output_tokens)
        call_id = None
        with self._changed:
            while True:
                with transaction() as session:
                    if within_budget(session, self._world_id, self._day, self._settings, most):
                        call_id = book(session, self._world_id, agent_id, self._day, "ceo", self._provider, model, most)
                if call_id is not None or not self._running:
                    break
                self._changed.wait()
            if call_id is not None:
                self._running += 1
        try:
            yield call_id
        finally:
            if call_id is not None:
                with self._changed:
                    self._running -= 1
                    self._changed.notify_all()


def _timed(provider: CeoProvider, brief: Brief, feedback: str | None) -> Reply:
    """A provider should not raise. If one does, that is one failed call and not the end of the world."""
    started = time.monotonic()
    try:
        reply = provider.decide(brief, feedback)
    except Exception as error:
        # The message may quote anything, so only its type is stored; the details go to the log.
        log.exception("Provider %s failed for %s on day %s", provider.name, brief.persona.name, brief.day)
        reply = Reply(provider.name, "unknown", None, error=f"provider error: {type(error).__name__}", retryable=False)
    return reply if reply.latency_ms else replace(reply, latency_ms=int((time.monotonic() - started) * 1000))


def _record_call(session: Session, world_id: int, agent_id: int, day: int, reply: Reply, problem: str) -> None:
    session.add(
        AiCall(
            world_id=world_id, agent_id=agent_id, day=day, category="ceo", provider=reply.provider, model=reply.model[:120],
            ok=not problem, error=clean_text(problem, MAX_TEXT) or None, input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens, cache_read_tokens=reply.cache_read_tokens,
            cache_write_tokens=reply.cache_write_tokens, cost_usd=reply.cost_usd, usage_estimated=reply.usage_estimated,
            latency_ms=reply.latency_ms,
        )
    )


def _ask_model(provider: CeoProvider, brief: Brief, agent_id: int, budget: _Budget, attempts: int) -> tuple[CeoDecision | None, Reply | None, str]:
    """Ask a paid provider, with bounded retries that tell it what was wrong."""
    feedback, problem = None, ""
    for _ in range(attempts):
        with budget.reserve(brief, agent_id) as call_id:
            if call_id is None:
                return None, None, problem or "AI budget reached"
            reply = _timed(provider, brief, feedback)
            decision, problem = check(reply.data, brief.report) if reply.data is not None else (None, reply.error or "no answer")
            with transaction() as session:
                settle(session, call_id, reply, problem)
        if decision:
            return decision, reply, ""
        if not reply.retryable:
            break
        feedback = problem
    return None, None, problem


# --- storing -------------------------------------------------------------------------------------------------


def _notify(session: Session, world_id: int) -> None:
    session.execute(text("select pg_notify('chaos_updates', :payload)"), {"payload": json.dumps({"type": "agents", "world_id": world_id})})


def _store(
    session: Session, world_id: int, company_id: int, agent_id: int, day: int, decision: CeoDecision, reply: Reply,
    source: str, problem: str,
) -> None:
    row = AgentDecision(
        world_id=world_id, agent_id=agent_id, company_id=company_id, day=day, status="pending",
        decision_type=decision.decision_type, reasoning_summary=decision.reasoning_summary,
        expected_outcome=decision.expected_outcome, risk_assessment=decision.risk_assessment, provider=reply.provider,
        model=reply.model[:120], source=source, used_fallback=source == "fallback", error=clean_text(problem, MAX_TEXT) or None, latency_ms=reply.latency_ms,
    )
    session.add(row)
    session.flush()
    session.add_all(
        DecisionAction(
            decision_id=row.id, position=position, type=str(action.get("type") or "unknown")[:120], parameters=action,
            status="pending", detail="",
        )
        for position, action in enumerate(decision.actions)
    )
    agent = session.get_one(Agent, agent_id)
    agent.status, agent.status_since = "idle", utcnow()
    _notify(session, world_id)


def load_brief(session: Session, company_id: int, day: int) -> tuple[int, Brief]:
    """The agent's id and everything it may know today."""
    ceo, agent, report, seed = session.execute(
        select(Ceo, Agent, CompanyReport, World.seed)
        .join_from(Ceo, Company, Company.ceo_id == Ceo.id)
        .join(Agent, Agent.ceo_id == Ceo.id)
        .join(CompanyReport, (CompanyReport.company_id == Company.id) & (CompanyReport.day == day))
        .join(World, World.id == Company.world_id)
        .where(Company.id == company_id)
    ).one()
    persona = Persona(
        name=ceo.name, archetype=ceo.archetype, personality=ceo.personality, background=ceo.background,
        risk_tolerance=ceo.risk_tolerance, innovation=ceo.innovation, competitiveness=ceo.competitiveness,
        financial_discipline=ceo.financial_discipline, negotiation_style=ceo.negotiation_style, ambition=ceo.ambition,
        business_strategy=ceo.business_strategy, learned=agent.learned or {},
    )
    return agent.id, Brief(
        seed=seed, day=day, persona=persona, report=report.content,
        memories=retrieve(session, agent.id, report.content, day), decisions=recent_decisions(session, agent.id, day), mind=agent.mind or {},
    )


def _standing_plan(session: Session, agent_id: int, brief: Brief, every: int) -> AgentDecision | None:
    """The last real decision, when today is not a thinking day and nothing calls for a new one."""
    company, finance = brief.report.get("company") or {}, brief.report.get("finance") or {}
    urgent = (
        company.get("status") != "active" or company.get("established") is False or Decimal(str(finance.get("unpaid_obligations") or 0)) > 0
        or brief.report.get("proposals_received")
    )
    if every <= 1 or urgent:
        return None
    last = session.scalar(
        select(AgentDecision).where(AgentDecision.agent_id == agent_id, AgentDecision.day < brief.day, AgentDecision.source == "ai")
        .order_by(AgentDecision.day.desc()).limit(1)
    )
    return last if last and brief.day - last.day < every else None


def _keep_to(plan: AgentDecision) -> CeoDecision:
    return CeoDecision.model_validate({
        **HOLD, "reasoning_summary": f"Keeps to the plan of day {plan.day}: {plan.reasoning_summary}"[:MAX_TEXT], "expected_outcome": plan.expected_outcome,
    })


def _decide_offline(brief: Brief) -> tuple[CeoDecision, Reply, str]:
    reply = _timed(MockCeoProvider(), brief, None)
    decision, problem = check(reply.data, brief.report) if reply.data is not None else (None, reply.error or "no answer")
    if decision:
        return decision, reply, ""
    log.error("The offline strategist gave no usable decision for %s on day %s: %s", brief.persona.name, brief.day, problem)
    return CeoDecision.model_validate(HOLD), reply, problem


def _decide(world_id: int, company_id: int, day: int, provider: CeoProvider | None, budget: _Budget, attempts: int) -> None:
    """One CEO, one day. `provider` is None when the offline strategist is the configured one."""
    if provider is None:
        with transaction() as session:
            agent_id, brief = load_brief(session, company_id, day)
            decision, reply, problem = _decide_offline(brief)
            _record_call(session, world_id, agent_id, day, reply, problem)
            _store(session, world_id, company_id, agent_id, day, decision, reply, "mock", problem)
        return
    with transaction() as session:
        agent_id, brief = load_brief(session, company_id, day)
        if standing := _standing_plan(session, agent_id, brief, get_settings().ceo_think_every_days):
            plan = Reply(standing.provider, standing.model, None)
            _store(session, world_id, company_id, agent_id, day, _keep_to(standing), plan, "cached", "")
            return
        agent = session.get_one(Agent, agent_id)
        agent.status, agent.status_since = "thinking", utcnow()
        _notify(session, world_id)
    decided, answer, problem = _ask_model(provider, brief, agent_id, budget, attempts)
    if decided and answer:
        with transaction() as session:
            _store(session, world_id, company_id, agent_id, day, decided, answer, "ai", "")
        return
    log.warning("No usable AI decision for %s on day %s: %s", brief.persona.name, day, problem)
    if get_settings().ai_fallback == "hold":
        with transaction() as session:
            _store(session, world_id, company_id, agent_id, day, CeoDecision.model_validate(HOLD), Reply("none", "none", None), "fallback", problem)
        return
    decision, reply, offline_problem = _decide_offline(brief)
    with transaction() as session:
        _record_call(session, world_id, agent_id, day, reply, offline_problem)
        _store(session, world_id, company_id, agent_id, day, decision, reply, "fallback", "; ".join(filter(None, [problem, offline_problem])))


def configured_provider(settings: Settings) -> CeoProvider | None:
    return ClaudeCeoProvider(settings) if settings.ai_provider == "anthropic" else None


def gather_decisions(world_id: int, day: int, *, provider: CeoProvider | None = None) -> None:
    """Store one decision for every live company that has a report for `day` and has not decided yet."""
    settings = get_settings()
    provider = provider or configured_provider(settings)
    with transaction() as session:
        answered = exists().where(AgentDecision.agent_id == Agent.id, AgentDecision.day == day)
        waiting = list(
            session.scalars(
                select(Company.id)
                .join(CompanyReport, (CompanyReport.company_id == Company.id) & (CompanyReport.day == day))
                .join(Agent, Agent.ceo_id == Company.ceo_id)
                .where(Company.world_id == world_id, Company.status.in_(LIVE), ~answered)
                .order_by(Company.id)
            )
        )
    budget = _Budget(settings, world_id, day, provider.name if provider else "mock")

    def one(company_id: int) -> None:
        try:
            _decide(world_id, company_id, day, provider, budget, settings.ai_max_attempts)
        except IntegrityError:
            # Another worker answered for this CEO first. Its decision stands.
            with transaction() as session:
                taken = session.scalar(select(AgentDecision.id).where(AgentDecision.company_id == company_id, AgentDecision.day == day))
            if taken is None:
                log.exception("No decision stored for company %s on day %s", company_id, day)
        except Exception:
            # This company does without a decision today. If the database itself is down, the tick fails and is retried.
            log.exception("No decision for company %s on day %s", company_id, day)

    if provider is None:
        for company_id in waiting:
            one(company_id)
    elif waiting:
        with ThreadPoolExecutor(max_workers=min(settings.ai_concurrency, len(waiting)), thread_name_prefix="ceo") as pool:
            list(pool.map(one, waiting))
