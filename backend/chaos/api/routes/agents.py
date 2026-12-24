"""The CEOs, what they decided, what they remember, and what running them costs."""

from collections import defaultdict
from collections.abc import Sequence
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from ...config import get_settings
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
    World,
)
from ..deps import Before, Db, Limit, LiveWorld, PathId, company_refs, company_summaries, counts
from ..schemas import (
    ActionOut,
    AgentActivityOut,
    AgentOut,
    CeoDetail,
    CeoMemoryOut,
    CeoRef,
    CeoSummary,
    DecisionOut,
    DecisionPage,
    MemoryOut,
    ProviderUsage,
)

router = APIRouter()


REFERENCES: dict[str, type[Product | Company | Supplier | Property]] = {
    "product_id": Product, "company_id": Company, "to_company_id": Company, "supplier_id": Supplier, "property_id": Property,
}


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
    actions: dict[int, list[ActionOut]] = defaultdict(list)
    for a in stored:
        actions[a.decision_id].append(
            ActionOut(
                position=a.position, type=a.type, parameters=a.parameters, status=a.status, detail=a.detail,
                names={key: named[key][value] for key, value in _references(a) if value in named[key]},
            )
        )
    return [
        DecisionOut(
            id=d.id, ceo=ceos[d.agent_id], company=refs[d.company_id], day=d.day, status=d.status,
            decision_type=d.decision_type, reasoning_summary=d.reasoning_summary, expected_outcome=d.expected_outcome,
            risk_assessment=d.risk_assessment, provider=d.provider, model=d.model, used_fallback=d.used_fallback,
            error=d.error, latency_ms=d.latency_ms, outcome_score=d.outcome_score, outcome_summary=d.outcome_summary,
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
                last_decision_day=d.day if d else None, last_decision_status=d.status if d else None,
                last_latency_ms=d.latency_ms if d else None,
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
        ProviderUsage(
            provider=r.provider, model=r.model, category=r.category, calls=r.calls, failures=r.failures,
            input_tokens=int(r.input), output_tokens=int(r.output), cost_usd=r.cost, average_latency_ms=float(r.latency),
        )
        for r in session.execute(
            select(
                AiCall.provider, AiCall.model, AiCall.category, func.count().label("calls"),
                func.count().filter(AiCall.ok.is_(False)).label("failures"), func.sum(AiCall.input_tokens).label("input"),
                func.sum(AiCall.output_tokens).label("output"), func.sum(AiCall.cost_usd).label("cost"),
                func.avg(AiCall.latency_ms).label("latency"),
            )
            .where(AiCall.world_id == world.id).group_by(AiCall.provider, AiCall.model, AiCall.category)
            .order_by(func.count().desc())
        )
    ]
    tokens_today = session.scalar(
        select(func.coalesce(func.sum(AiCall.input_tokens + AiCall.output_tokens), 0))
        .where(AiCall.world_id == world.id, AiCall.day == world.day)
    )
    fallback = session.scalar(
        select(func.count()).where(AgentDecision.world_id == world.id, AgentDecision.used_fallback.is_(True))
    )
    recent = session.scalars(
        select(AgentDecision).where(AgentDecision.world_id == world.id).order_by(AgentDecision.id.desc()).limit(limit)
    ).all()
    settings = get_settings()
    return AgentActivityOut(
        agents=agents, decisions_by_status=counts(decisions), actions_by_status=counts(actions),
        fallback_decisions=fallback or 0, usage=usage, tokens_today=int(tokens_today or 0),
        daily_token_budget=settings.ai_daily_token_budget, cost_total_usd=sum((u.cost_usd for u in usage), Decimal(0)),
        total_cost_budget_usd=settings.ai_total_cost_budget_usd, recent_decisions=_decisions(session, world, recent),
    )
