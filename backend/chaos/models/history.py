"""What happened: events, news, ticks, snapshots and the audit trail."""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, euro, fk, long, pk, short, ts


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_world_tick", "world_id", "tick"),
        Index("ix_events_world_major", "world_id", "major", "tick"),
    )
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id", index=False)
    tick: Mapped[int]
    day: Mapped[int]
    kind: Mapped[short]
    category: Mapped[short]  # world | company | market | finance | labour | deal
    title: Mapped[str]
    description: Mapped[long]
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    major: Mapped[bool] = mapped_column(default=False)
    company_id: Mapped[int | None] = fk("companies.id", nullable=True)
    other_company_id: Mapped[int | None] = fk("companies.id", nullable=True, index=False)
    region_id: Mapped[int | None] = fk("regions.id", nullable=True, index=False)
    market_id: Mapped[int | None] = fk("markets.id", nullable=True, index=False)
    end_day: Mapped[int | None]  # last day a world event's effects apply


class NewsArticle(Base):
    __tablename__ = "news_articles"
    __table_args__ = (Index("ix_news_articles_world_day", "world_id", "day"),)
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id", index=False)
    day: Mapped[int]
    category: Mapped[short]
    headline: Mapped[str]
    body: Mapped[str]
    importance: Mapped[int]
    author: Mapped[short]  # template | provider name


class NewsArticleEvent(Base):
    """The event records an article is based on."""

    __tablename__ = "news_article_events"
    article_id: Mapped[int] = mapped_column(ForeignKey("news_articles.id"), primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), primary_key=True)


class SimulationTick(Base):
    __tablename__ = "simulation_ticks"
    __table_args__ = (
        UniqueConstraint("world_id", "tick"),
        CheckConstraint("status in ('running','completed','failed')", name="status"),
    )
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id", index=False)
    tick: Mapped[int]
    day: Mapped[int]
    hour: Mapped[int]
    steps: Mapped[str]
    status: Mapped[short]
    attempts: Mapped[int] = mapped_column(default=1)
    worker: Mapped[short]
    error: Mapped[str | None]
    duration_ms: Mapped[int | None]
    started_at: Mapped[ts]
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EconomySnapshot(Base):
    """Daily macro statistics plus a checksum of the complete simulation state."""

    __tablename__ = "economy_snapshots"
    __table_args__ = (UniqueConstraint("world_id", "day"),)
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id", index=False)
    day: Mapped[int]
    gdp: Mapped[euro]
    consumer_spending: Mapped[euro]
    company_revenue: Mapped[euro]
    company_profit: Mapped[euro]
    company_cash: Mapped[euro]
    company_valuation: Mapped[euro]
    government_cash: Mapped[euro]
    household_cash: Mapped[euro]
    outstanding_loans: Mapped[euro]
    money_supply: Mapped[euro]
    average_wage: Mapped[euro]
    price_index: Mapped[float]
    inflation: Mapped[float]  # 7-day change in the price index
    growth: Mapped[float]  # 7-day change in GDP
    unemployment: Mapped[float]
    confidence: Mapped[float]
    active_companies: Mapped[int]
    transactions: Mapped[int]
    resource_prices: Mapped[dict[str, Any]] = mapped_column(default=dict)
    state_hash: Mapped[str]


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[pk]
    world_id: Mapped[int | None] = fk("worlds.id", nullable=True)
    at: Mapped[ts]
    actor: Mapped[short]
    action: Mapped[short]
    detail: Mapped[dict[str, Any]] = mapped_column(default=dict)



