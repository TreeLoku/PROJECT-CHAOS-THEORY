"""CEOs, the agents that play them, and what they remember and decide."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, fk, long, pk, short, ts


class Ceo(Base):
    __tablename__ = "ceos"
    __table_args__ = (UniqueConstraint("world_id", "name"),)
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id", index=False)
    name: Mapped[short]
    archetype: Mapped[short]
    personality: Mapped[long]
    background: Mapped[long]
    risk_tolerance: Mapped[int]
    innovation: Mapped[int]
    competitiveness: Mapped[int]
    financial_discipline: Mapped[int]
    negotiation_style: Mapped[long]
    ambition: Mapped[long]
    business_strategy: Mapped[long]


class Agent(Base):
    __tablename__ = "agents"
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    kind: Mapped[short]  # ceo | news
    ceo_id: Mapped[int | None] = fk("ceos.id", nullable=True)
    status: Mapped[short] = mapped_column(default="idle")  # idle | thinking | retired
    status_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    learned: Mapped[dict[str, Any]] = mapped_column(default=dict)  # tendencies tuned by measured outcomes
    mind: Mapped[dict[str, Any]] = mapped_column(default=dict)  # agents.minds.Mind: mood, needs, feelings, goal; {} until the first night


class AgentMemory(Base):
    __tablename__ = "agent_memories"
    __table_args__ = (
        CheckConstraint("scope in ('short','long')", name="scope"),
        Index("ix_agent_memories_lookup", "agent_id", "scope", "day"),
    )
    id: Mapped[pk]
    agent_id: Mapped[int] = fk("agents.id", index=False)
    scope: Mapped[short]
    kind: Mapped[short]  # decision | competitor | problem | lesson | success | failure | relationship | negotiation | strategy | digest
    content: Mapped[str]
    tags: Mapped[list[Any]] = mapped_column(default=list)
    importance: Mapped[float]
    day: Mapped[int]
    event_id: Mapped[int | None] = fk("events.id", nullable=True, index=False)
    decision_id: Mapped[int | None] = fk("agent_decisions.id", nullable=True, index=False)


class CompanyReport(Base):
    __tablename__ = "company_reports"
    __table_args__ = (UniqueConstraint("company_id", "day"),)
    id: Mapped[pk]
    company_id: Mapped[int] = fk("companies.id", index=False)
    day: Mapped[int]
    content: Mapped[dict[str, Any]]


class AgentDecision(Base):
    __tablename__ = "agent_decisions"
    __table_args__ = (
        UniqueConstraint("agent_id", "day"),  # one decision per CEO per day, even across crashes
        CheckConstraint("status in ('pending','executed','failed')", name="status"),
        CheckConstraint("source in ('ai','mock','cached','fallback')", name="source"),
        Index("ix_agent_decisions_world_day", "world_id", "day"),
    )
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id", index=False)
    agent_id: Mapped[int] = fk("agents.id", index=False)
    company_id: Mapped[int] = fk("companies.id")
    day: Mapped[int]
    status: Mapped[short] = mapped_column(default="pending")
    decision_type: Mapped[short]
    reasoning_summary: Mapped[long]
    expected_outcome: Mapped[long]
    risk_assessment: Mapped[short]
    provider: Mapped[short]
    model: Mapped[short]
    # ai: a real model answered. mock: the offline strategist, as configured. cached: no new call, the CEO keeps to its
    # last real decision. fallback: a real model was configured but gave no usable answer; `error` says why.
    source: Mapped[short] = mapped_column(default="mock")
    used_fallback: Mapped[bool] = mapped_column(default=False)
    error: Mapped[str | None]
    latency_ms: Mapped[int] = mapped_column(default=0)
    outcome_score: Mapped[float | None]
    outcome_summary: Mapped[str | None]
    created_at: Mapped[ts]


class DecisionAction(Base):
    __tablename__ = "decision_actions"
    __table_args__ = (
        UniqueConstraint("decision_id", "position"),
        CheckConstraint("status in ('pending','executed','rejected','failed')", name="status"),
    )
    id: Mapped[pk]
    decision_id: Mapped[int] = fk("agent_decisions.id", index=False)
    position: Mapped[int]
    type: Mapped[short]
    parameters: Mapped[dict[str, Any]]
    status: Mapped[short] = mapped_column(default="pending")
    detail: Mapped[long]


class AiCall(Base):
    """Every provider call, for budgets and for the agent activity page."""

    __tablename__ = "ai_calls"
    __table_args__ = (Index("ix_ai_calls_world_day", "world_id", "day"),)
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id", index=False)
    agent_id: Mapped[int | None] = fk("agents.id", nullable=True)
    day: Mapped[int]
    category: Mapped[short]
    provider: Mapped[short]
    model: Mapped[short]
    ok: Mapped[bool]
    error: Mapped[str | None]
    input_tokens: Mapped[int] = mapped_column(default=0)  # all input, including both cache figures
    output_tokens: Mapped[int] = mapped_column(default=0)
    cache_read_tokens: Mapped[int] = mapped_column(default=0)
    cache_write_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    # The provider reported no usage, so tokens and cost are an assumed worst case. They guard the budget and are no measurement.
    usage_estimated: Mapped[bool] = mapped_column(default=False)
    latency_ms: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[ts]
