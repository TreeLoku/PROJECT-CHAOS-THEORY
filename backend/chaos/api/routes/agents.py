"""The CEOs, what they decided, what they remember, and what running them costs."""

from collections import defaultdict
from collections.abc import Sequence
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import RowMapping, exists, func, select, tuple_
from sqlalchemy.dialects.postgresql import aggregate_order_by, distinct_on
from sqlalchemy.orm import Session

from ...agents.budget import UNFINISHED
from ...config import Settings, get_settings
from ...models import (
    Agent,
    AgentDecision,
    AgentMemory,
    AiCall,
    Ceo,
    Company,
    DecisionAction,
    Product,
    Property,
    Supplier,
    Visit,
    World,
)
from ..deps import (
    Before,
    Db,
    Limit,
    LiveWorld,
    PathId,
    company_refs,
    company_summaries,
    counts,
    mind_of,
    operating,
)
from ..schemas import (
    ActionOut,
    ActionVisit,
    AgentActivityOut,
    AgentOut,
    AiMode,
    AiUsage,
    CeoDetail,
    CeoMemoryOut,
    CeoRef,
    CeoSummary,
    DecisionOut,
    DecisionPage,
    DecisionUsage,
    MemoryOut,
    ProviderUsage,
)

router = APIRouter()

Mode = Literal["mock", "no_key", "budget_reached", "failing", "waiting", "active"]


REFERENCES: dict[str, type[Product | Company | Supplier | Property]] = {
    "product_id": Product, "company_id": Company, "to_company_id": Company, "supplier_id": Supplier, "property_id": Property,
}


# The offline strategist is recorded as a call too, but it is not an AI request.
REAL = AiCall.provider != "mock"
# A request is entered before it is sent. Until its answer is in, it has not failed.
FINISHED = AiCall.error.is_distinct_from(UNFINISHED)
_reported, _assumed = AiCall.usage_estimated.is_(False), AiCall.usage_estimated.is_(True)


def _total(column: Any, condition: Any) -> Any:
    return func.coalesce(func.sum(column).filter(condition), 0)


USAGE = (
    func.count().label("requests"),
    func.count().filter(AiCall.ok.is_(False), FINISHED).label("failed"),
    _total(AiCall.input_tokens, _reported).label("input_tokens"),
    _total(AiCall.output_tokens, _reported).label("output_tokens"),
    _total(AiCall.cache_read_tokens, _reported).label("cache_read_tokens"),
    _total(AiCall.cache_write_tokens, _reported).label("cache_write_tokens"),
    _total(AiCall.cost_usd, _reported).label("cost_usd"),
    func.coalesce(func.sum(AiCall.latency_ms), 0).label("latency_ms"),
    func.count().filter(_assumed).label("assumed_requests"),
    _total(AiCall.input_tokens + AiCall.output_tokens, _assumed).label("assumed_tokens"),
    _total(AiCall.cost_usd, _assumed).label("assumed_cost_usd"),
)


def _usage(row: RowMapping) -> dict[str, Any]:
    return {field: row[field] for field in AiUsage.model_fields}


def _decision_usage(session: Session, world: World, rows: Sequence[AgentDecision]) -> dict[tuple[int, int], DecisionUsage]:
    """What each of these decisions took, by agent and day. A CEO decides at most once a day."""
    query = (
        select(
            AiCall.agent_id, AiCall.day, *USAGE,
            func.max(AiCall.provider).label("provider"),
            # A retry can end up at another model; the last one gave the answer.
            func.array_agg(aggregate_order_by(AiCall.model, AiCall.id.desc())).label("models"),
        )
        .where(
            AiCall.world_id == world.id, AiCall.category == "ceo", REAL,
            tuple_(AiCall.agent_id, AiCall.day).in_([(d.agent_id, d.day) for d in rows]),
        )
        .group_by(AiCall.agent_id, AiCall.day)
    )
    return {
        (r["agent_id"], r["day"]): DecisionUsage(provider=r["provider"], model=r["models"][0], **_usage(r))
        for r in session.execute(query).mappings()
    }


def _latency(decision: AgentDecision, usage: dict[tuple[int, int], DecisionUsage]) -> int | None:
    if decision.source == "cached":
        return None  # nobody was asked
    asked = usage.get((decision.agent_id, decision.day))
    return asked.latency_ms if asked else decision.latency_ms


def _mode(session: Session, world: World, settings: Settings, budget_full: bool) -> AiMode:
    def answer(mode: Mode, error: str | None = None) -> AiMode:
        return AiMode(
            mode=mode, provider=settings.ai_provider, model=settings.ceo_model, last_error=error,
            think_every_days=settings.ceo_think_every_days, fallback=settings.ai_fallback,
        )

    if settings.ai_provider == "mock":
        return answer("mock")
    if not (settings.anthropic_api_key and settings.anthropic_api_key.get_secret_value()):
        return answer("no_key")
    # Calls still in flight are held against the budget at their worst case, so it can be used up before the totals say so.
    refused = session.scalar(
        select(exists().where(
            AgentDecision.world_id == world.id, AgentDecision.day == world.day, AgentDecision.source == "fallback",
            AgentDecision.error.istartswith("AI budget"),
        ))
    )
    if budget_full or refused:
        return answer("budget_reached")
    ceo_calls = select(AiCall).where(AiCall.world_id == world.id, AiCall.category == "ceo", REAL, FINISHED)
    last = session.scalar(ceo_calls.order_by(AiCall.id.desc()).limit(1))
    if last is None:
        return answer("waiting")
    # One bad answer is not an outage: only a day on which nothing succeeded is.
    if session.scalar(select(ceo_calls.where(AiCall.day == last.day, AiCall.ok.is_(True)).exists())):
        return answer("active")
    return answer("failing", last.error)


def _references(action: DecisionAction) -> list[tuple[str, int]]:
    """The ids an action mentions. They come from an agent, so anything that is not a plausible id is skipped."""
    values = ((key, action.parameters.get(key)) for key in REFERENCES)
    return [(k, v) for k, v in values if isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2**63]


def _names(session: Session, world: World, actions: Sequence[DecisionAction]) -> dict[str, dict[int, str]]:
    wanted: dict[str, set[int]] = {key: set() for key in REFERENCES}
    for action in actions:
        for key, value in _references(action):
            wanted[key].add(value)
    return {
        key: dict(
            session.execute(select(model.id, model.name).where(model.world_id == world.id, model.id.in_(wanted[key]))).all()  # type: ignore[arg-type]
        ) if wanted[key] else {}
        for key, model in REFERENCES.items()
    }


def _decisions(session: Session, world: World, rows: Sequence[AgentDecision]) -> list[DecisionOut]:
    if not rows:
        return []
    refs = company_refs(session, world.id)
    ceos = {
        agent_id: CeoRef.model_validate(ceo)
        for agent_id, ceo in session.execute(
            select(Agent.id, Ceo).join(Ceo, Ceo.id == Agent.ceo_id).where(Agent.world_id == world.id)
        )
    }
    stored = session.scalars(
        select(DecisionAction).where(DecisionAction.decision_id.in_([d.id for d in rows])).order_by(DecisionAction.position)
    ).all()
    named = _names(session, world, stored)
    usage = _decision_usage(session, world, rows)
    visits = {
        v.decision_action_id: ActionVisit.model_validate(v)
        for v in session.scalars(select(Visit).where(Visit.decision_action_id.in_([a.id for a in stored])))
    }
    actions: dict[int, list[ActionOut]] = defaultdict(list)
    for a in stored:
        actions[a.decision_id].append(
            ActionOut(
                position=a.position, type=a.type, parameters=a.parameters, status=a.status, detail=a.detail,
                visit=visits.get(a.id),
                names={key: named[key][value] for key, value in _references(a) if value in named[key]},
            )
        )
    return [
        DecisionOut(
            id=d.id, ceo=ceos[d.agent_id], company=refs[d.company_id], day=d.day, status=d.status,
            decision_type=d.decision_type, reasoning_summary=d.reasoning_summary, expected_outcome=d.expected_outcome,
            risk_assessment=d.risk_assessment, provider=d.provider, model=d.model, source=d.source,
            usage=usage.get((d.agent_id, d.day)), error=d.error, latency_ms=d.latency_ms, outcome_score=d.outcome_score, outcome_summary=d.outcome_summary,
            created_at=d.created_at, actions=actions[d.id],
        )
        for d in rows
    ]


def _ceos(session: Session, world: World, ceo_id: int | None = None) -> list[tuple[CeoSummary, Ceo, Agent]]:
    companies = {c.ceo.id: c for c in company_summaries(session, world)}
    stats = {
        r.agent_id: r
        for r in session.execute(
            select(
                AgentDecision.agent_id, func.count().label("n"), func.max(AgentDecision.day).label("day"),
                func.avg(AgentDecision.outcome_score).label("score"),
            ).where(AgentDecision.world_id == world.id).group_by(AgentDecision.agent_id)
        )
    }
    query = select(Ceo, Agent).join(Agent, Agent.ceo_id == Ceo.id).where(Ceo.world_id == world.id).order_by(Ceo.id)
    if ceo_id is not None:
        query = query.where(Ceo.id == ceo_id)
    result = []
    for ceo, agent in session.execute(query):
        s = stats.get(agent.id)
        summary = CeoSummary(
            id=ceo.id, name=ceo.name, archetype=ceo.archetype, personality=ceo.personality,
            risk_tolerance=ceo.risk_tolerance, innovation=ceo.innovation, competitiveness=ceo.competitiveness,
            financial_discipline=ceo.financial_discipline, agent_status=agent.status, company=companies[ceo.id],
            decisions=s.n if s else 0, last_decision_day=s.day if s else None, average_outcome=s.score if s else None,
        )
        result.append((summary, ceo, agent))
    return result


def _agent_of(session: Session, world: World, ceo_id: int) -> Agent:
    agent = session.scalar(select(Agent).where(Agent.ceo_id == ceo_id, Agent.world_id == world.id))
    if agent is None:
        raise HTTPException(404, "No such CEO.")
    return agent


@router.get("/ceos", tags=["ceos"])
def get_ceos(session: Db, world: LiveWorld) -> list[CeoSummary]:
    return [summary for summary, _, _ in _ceos(session, world)]


@router.get("/ceos/{ceo_id}", tags=["ceos"])
def get_ceo(session: Db, world: LiveWorld, ceo_id: PathId) -> CeoDetail:
    found = _ceos(session, world, ceo_id)
    if not found:
        raise HTTPException(404, "No such CEO.")
    summary, ceo, agent = found[0]
    actions = session.execute(
        select(DecisionAction.status, func.count())
        .join(AgentDecision, AgentDecision.id == DecisionAction.decision_id)
        .where(AgentDecision.agent_id == agent.id).group_by(DecisionAction.status)
    ).all()
    return CeoDetail(
        **dict(summary), background=ceo.background, negotiation_style=ceo.negotiation_style, ambition=ceo.ambition,
        business_strategy=ceo.business_strategy, learned=agent.learned, actions_by_status=counts(actions),
        mind=mind_of(agent.mind, summary.company.id, operating(session, world)),
    )


@router.get("/ceos/{ceo_id}/decisions", tags=["ceos"])
def get_decisions(
    session: Db, world: LiveWorld, ceo_id: PathId, limit: Limit = 20, before: Before = None
) -> DecisionPage:
    agent = _agent_of(session, world, ceo_id)
    query = select(AgentDecision).where(AgentDecision.agent_id == agent.id).order_by(AgentDecision.id.desc())
    if before:
        query = query.where(AgentDecision.id < before)
    rows = session.scalars(query.limit(limit + 1)).all()
    return DecisionPage(
        items=_decisions(session, world, rows[:limit]), next_before=rows[limit - 1].id if len(rows) > limit else None
    )


@router.get("/ceos/{ceo_id}/memory", tags=["ceos"])
def get_memory(
    session: Db, world: LiveWorld, ceo_id: PathId, limit: Annotated[int, Query(ge=1, le=200)] = 40
) -> CeoMemoryOut:
    agent = _agent_of(session, world, ceo_id)

    def recall(scope: str, *order) -> list[MemoryOut]:  # type: ignore[no-untyped-def]
        query = select(AgentMemory).where(AgentMemory.agent_id == agent.id, AgentMemory.scope == scope)
        return [MemoryOut.model_validate(m) for m in session.scalars(query.order_by(*order).limit(limit))]

    return CeoMemoryOut(
        short_term=recall("short", AgentMemory.day.desc(), AgentMemory.id.desc()),
        long_term=recall("long", AgentMemory.importance.desc(), AgentMemory.day.desc(), AgentMemory.id.desc()),
    )


@router.get("/agents/activity", tags=["agents"])
def get_activity(session: Db, world: LiveWorld, limit: Limit = 30) -> AgentActivityOut:
    refs = company_refs(session, world.id)
    latest = {
        d.agent_id: d
        for d in session.scalars(
            select(AgentDecision).where(AgentDecision.world_id == world.id)
            .ext(distinct_on(AgentDecision.agent_id)).order_by(AgentDecision.agent_id, AgentDecision.day.desc())
        )
    }
    spent_on = _decision_usage(session, world, list(latest.values()))
    agents = []
    for agent, ceo, company_id in session.execute(
        select(Agent, Ceo, Company.id).outerjoin(Ceo, Ceo.id == Agent.ceo_id).outerjoin(Company, Company.ceo_id == Ceo.id)
        .where(Agent.world_id == world.id).order_by(Agent.ceo_id.nulls_last(), Agent.id)
    ):
        d = latest.get(agent.id)
        agents.append(
            AgentOut(
                id=agent.id, kind=agent.kind, name=ceo.name if ceo else "News Director", ceo_id=agent.ceo_id,
                company=refs.get(company_id), status=agent.status, status_since=agent.status_since,
                last_decision_day=d.day if d else None, last_decision_status=d.status if d else None, last_decision_source=d.source if d else None,
                last_latency_ms=_latency(d, spent_on) if d else None,
            )
        )
    decisions = session.execute(
        select(AgentDecision.status, func.count()).where(AgentDecision.world_id == world.id).group_by(AgentDecision.status)
    ).all()
    actions = session.execute(
        select(DecisionAction.status, func.count())
        .join(AgentDecision, AgentDecision.id == DecisionAction.decision_id)
        .where(AgentDecision.world_id == world.id).group_by(DecisionAction.status)
    ).all()
    usage = [
        ProviderUsage(provider=r["provider"], model=r["model"], category=r["category"], **_usage(r))
        for r in session.execute(
            select(AiCall.provider, AiCall.model, AiCall.category, *USAGE)
            .where(AiCall.world_id == world.id, REAL).group_by(AiCall.provider, AiCall.model, AiCall.category)
            .order_by(func.count().desc())
        ).mappings()
    ]
    total = AiUsage(**_usage(session.execute(select(*USAGE).where(AiCall.world_id == world.id, REAL)).mappings().one()))
    tokens_today = session.scalar(
        select(func.coalesce(func.sum(AiCall.input_tokens + AiCall.output_tokens), 0))
        .where(AiCall.world_id == world.id, AiCall.day == world.day)
    )
    sources = counts(
        session.execute(
            select(AgentDecision.source, func.count()).where(AgentDecision.world_id == world.id).group_by(AgentDecision.source)
        ).all()
    )
    recent = session.scalars(
        select(AgentDecision).where(AgentDecision.world_id == world.id).order_by(AgentDecision.id.desc()).limit(limit)
    ).all()
    settings = get_settings()
    spent = total.cost_usd + total.assumed_cost_usd
    full = int(tokens_today or 0) >= settings.ai_daily_token_budget or spent >= Decimal(str(settings.ai_total_cost_budget_usd))
    return AgentActivityOut(
        agents=agents, ai=_mode(session, world, settings, full), decisions_by_status=counts(decisions), actions_by_status=counts(actions),
        decisions_by_source={source: sources.get(source, 0) for source in ("ai", "mock", "cached", "fallback")},
        total=total, usage=usage, tokens_today=int(tokens_today or 0), daily_token_budget=settings.ai_daily_token_budget,
        total_cost_budget_usd=settings.ai_total_cost_budget_usd, recent_decisions=_decisions(session, world, recent),
    )
