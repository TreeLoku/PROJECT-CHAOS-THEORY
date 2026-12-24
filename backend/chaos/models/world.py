"""The world, its geography, and its markets."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, euro, fk, long, pk, short, ts


class World(Base):
    __tablename__ = "worlds"
    __table_args__ = (
        CheckConstraint("status in ('running','paused','halted','archived')", name="status"),
        CheckConstraint("speed > 0", name="speed"),
    )
    id: Mapped[pk]
    name: Mapped[short]
    seed: Mapped[int]
    status: Mapped[short] = mapped_column(default="paused")
    current_tick: Mapped[int] = mapped_column(default=-1)  # last completed virtual hour; -1 is genesis
    speed: Mapped[float] = mapped_column(default=1.0)  # virtual hours per real minute
    next_tick_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    step_requests: Mapped[int] = mapped_column(default=0)
    money_supply: Mapped[euro]
    sales_tax_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("0.08"))
    corporate_tax_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("0.20"))
    base_interest_rate: Mapped[Decimal] = mapped_column(Numeric(8, 6), default=Decimal("0.0006"))  # per day
    confidence: Mapped[float] = mapped_column(default=1.0)
    price_level: Mapped[float] = mapped_column(default=1.0)
    last_error: Mapped[str | None]
    worker_heartbeat: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[ts]

    @property
    def day(self) -> int:
        """Virtual day, counted from 1."""
        return max(self.current_tick, 0) // 24 + 1

    @property
    def hour(self) -> int:
        return max(self.current_tick, 0) % 24


class Entity(Base):
    """A legal person that can hold money: a company, household, supplier, founder or institution."""

    __tablename__ = "entities"
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    kind: Mapped[short]  # company | household | founder | supplier | government | bank | general
    name: Mapped[short]


class Region(Base):
    __tablename__ = "regions"
    __table_args__ = (UniqueConstraint("world_id", "key"),)
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    key: Mapped[short]
    name: Mapped[short]
    city: Mapped[short]
    description: Mapped[long]
    population_share: Mapped[float]
    income_index: Mapped[float]
    rent_index: Mapped[float]


class Property(Base):
    __tablename__ = "properties"
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    region_id: Mapped[int] = fk("regions.id")
    name: Mapped[short]
    kind: Mapped[short]  # studio | workshop | factory | outlet
    capacity: Mapped[int]
    daily_rent: Mapped[euro]
    tenant_company_id: Mapped[int | None] = fk("companies.id", nullable=True)
    leased_day: Mapped[int | None]
    last_company_id: Mapped[int | None] = fk("companies.id", nullable=True, index=False)  # who left, and when
    vacated_day: Mapped[int | None]


class Resource(Base):
    __tablename__ = "resources"
    __table_args__ = (UniqueConstraint("world_id", "key"),)
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    key: Mapped[short]
    name: Mapped[short]
    base_price: Mapped[euro]
    price: Mapped[euro]
    demand_ema: Mapped[float] = mapped_column(default=0.0)


class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    entity_id: Mapped[int] = fk("entities.id")
    resource_id: Mapped[int] = fk("resources.id")
    region_id: Mapped[int] = fk("regions.id")
    name: Mapped[short]
    price_factor: Mapped[float]
    daily_capacity: Mapped[int]
    sold_today: Mapped[int] = mapped_column(default=0)
    flexibility: Mapped[float]  # how much discount the supplier will concede, 0..1


class SupplierContract(Base):
    __tablename__ = "supplier_contracts"
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    company_id: Mapped[int] = fk("companies.id")
    supplier_id: Mapped[int] = fk("suppliers.id")
    discount_pct: Mapped[float]
    daily_volume: Mapped[int]
    start_day: Mapped[int]
    end_day: Mapped[int]


class Market(Base):
    """A product category consumers spend on. CEOs can open new ones."""

    __tablename__ = "markets"
    __table_args__ = (UniqueConstraint("world_id", "key"),)
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    key: Mapped[short]
    name: Mapped[short]
    description: Mapped[long]
    budget_weight: Mapped[float]
    reference_price: Mapped[euro]
    recipe: Mapped[dict[str, Any]]  # resource key -> units of material per unit of product
    labour_hours: Mapped[float]
    elasticity: Mapped[float]
    quality_weight: Mapped[float]
    perishable: Mapped[bool] = mapped_column(default=False)
    demand_index: Mapped[float] = mapped_column(default=1.0)
    parent_key: Mapped[str | None]
    opened_day: Mapped[int] = mapped_column(default=0)
    opened_by_company_id: Mapped[int | None] = fk("companies.id", nullable=True)


class Brand(Base):
    """An established competitor in one market: a real name with made-up prices and sales.

    Brands hold no money of their own (the incumbents do), so they never appear in a bankruptcy, a deal or an event."""

    __tablename__ = "brands"
    __table_args__ = (UniqueConstraint("market_id", "name"),)
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    market_id: Mapped[int] = fk("markets.id")
    name: Mapped[short]
    price_factor: Mapped[float]  # shelf price relative to the market's reference price
    popularity: Mapped[float]  # weight among the brands of one market


class BrandDay(Base):
    """What households bought from one brand on one day."""

    __tablename__ = "brand_days"
    __table_args__ = (UniqueConstraint("brand_id", "day"),)
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    brand_id: Mapped[int] = fk("brands.id")
    day: Mapped[int]
    units_sold: Mapped[int]
    revenue: Mapped[euro]


class MarketPrice(Base):
    """Daily market history. Sales figures are aggregated from `transactions`, never reported by agents."""

    __tablename__ = "market_prices"
    __table_args__ = (UniqueConstraint("market_id", "day"),)
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    market_id: Mapped[int] = fk("markets.id")
    day: Mapped[int]
    average_price: Mapped[euro]
    units_sold: Mapped[int]
    company_revenue: Mapped[euro]
    incumbent_revenue: Mapped[euro]
    products_offered: Mapped[int]
    demand_index: Mapped[float]
    concentration: Mapped[float]  # Herfindahl index over company sales, 0..1
