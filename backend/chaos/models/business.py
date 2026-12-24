"""Companies, people, products and the relationships between them."""

from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, euro, fk, long, pk, short


class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint("status in ('active','distressed','bankrupt','acquired')", name="status"),
        UniqueConstraint("world_id", "name"),
    )
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    entity_id: Mapped[int] = fk("entities.id")
    founder_entity_id: Mapped[int] = fk("entities.id")
    ceo_id: Mapped[int] = fk("ceos.id")
    name: Mapped[short]
    established: Mapped[bool] = mapped_column(default=False)  # false until the CEO founds the business
    status: Mapped[short] = mapped_column(default="active")
    mission: Mapped[long]
    strategy: Mapped[long]
    goals: Mapped[list[Any]] = mapped_column(default=list)
    home_region_id: Mapped[int | None] = fk("regions.id", nullable=True)
    focus_market_id: Mapped[int | None] = mapped_column(
        ForeignKey("markets.id", use_alter=True, name="fk_companies_focus_market_id_markets"), index=True
    )
    reputation: Mapped[float] = mapped_column(default=50.0)
    awareness: Mapped[float] = mapped_column(default=5.0)
    satisfaction: Mapped[float] = mapped_column(default=50.0)
    innovation: Mapped[float] = mapped_column(default=0.0)
    valuation: Mapped[euro]
    shares_outstanding: Mapped[int] = mapped_column(default=10_000)
    days_in_arrears: Mapped[int] = mapped_column(default=0)
    tax_loss_carryforward: Mapped[euro]
    founded_day: Mapped[int | None]
    closed_day: Mapped[int | None]
    acquired_by_company_id: Mapped[int | None] = fk("companies.id", nullable=True)


class CompanyRegion(Base):
    """Where a company may sell."""

    __tablename__ = "company_regions"
    __table_args__ = (UniqueConstraint("company_id", "region_id"),)
    id: Mapped[pk]
    company_id: Mapped[int] = fk("companies.id", index=False)
    region_id: Mapped[int] = fk("regions.id")
    opened_day: Mapped[int]


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("price > 0", name="price"),
        CheckConstraint("quality between 0 and 100", name="quality"),
        CheckConstraint("status in ('active','discontinued')", name="status"),
    )
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    company_id: Mapped[int] = fk("companies.id")
    market_id: Mapped[int] = fk("markets.id")
    name: Mapped[short]
    description: Mapped[long]
    tier: Mapped[short]  # economy | standard | premium
    price: Mapped[euro]
    quality: Mapped[float]
    status: Mapped[short] = mapped_column(default="active")
    production_target: Mapped[int] = mapped_column(default=0)
    launched_day: Mapped[int]
    rating: Mapped[float] = mapped_column(default=0.0)  # 0..5 stars, 0 until first sale
    rating_count: Mapped[int] = mapped_column(default=0)
    units_sold: Mapped[int] = mapped_column(default=0)
    sold_today: Mapped[int] = mapped_column(default=0)
    produced_today: Mapped[int] = mapped_column(default=0)
    unmet_demand: Mapped[int] = mapped_column(default=0)


class Inventory(Base):
    """Finished goods or raw materials, carried at total material cost so it always matches the ledger."""

    __tablename__ = "inventory"
    __table_args__ = (
        CheckConstraint("quantity >= 0 and total_cost >= 0", name="non_negative"),
        CheckConstraint("(product_id is null) <> (resource_id is null)", name="one_kind"),
        Index("uq_inventory_product", "product_id", unique=True, postgresql_where="product_id is not null"),
        Index(
            "uq_inventory_resource", "company_id", "resource_id", unique=True, postgresql_where="resource_id is not null"
        ),
    )
    id: Mapped[pk]
    company_id: Mapped[int] = fk("companies.id")
    product_id: Mapped[int | None] = fk("products.id", nullable=True, index=False)
    resource_id: Mapped[int | None] = fk("resources.id", nullable=True, index=False)
    quantity: Mapped[int] = mapped_column(default=0)
    total_cost: Mapped[euro]


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    entity_id: Mapped[int] = fk("entities.id")
    region_id: Mapped[int] = fk("regions.id")
    name: Mapped[short]
    segment: Mapped[short]
    income: Mapped[float]  # smoothed daily income, a statistic only
    price_sensitivity: Mapped[float]
    quality_sensitivity: Mapped[float]
    preferences: Mapped[dict[str, Any]]  # market key -> taste multiplier
    brand_loyalty: Mapped[dict[str, Any]] = mapped_column(default=dict)  # company id -> 0..1
    satisfaction: Mapped[float] = mapped_column(default=50.0)
    shopping_hour: Mapped[int] = mapped_column(index=True)
    budget_today: Mapped[euro]


class Employee(Base):
    __tablename__ = "employees"
    __table_args__ = (
        CheckConstraint("status in ('employed','unemployed')", name="status"),
        CheckConstraint("(company_id is null) or employer = 'company'", name="employer"),
    )
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    customer_id: Mapped[int] = fk("customers.id")
    region_id: Mapped[int] = fk("regions.id")
    name: Mapped[short]
    skill: Mapped[float]
    productivity: Mapped[float]
    salary_expectation: Mapped[euro]
    status: Mapped[short] = mapped_column(default="unemployed")
    employer: Mapped[str | None]  # company | general | government
    company_id: Mapped[int | None] = fk("companies.id", nullable=True)
    role: Mapped[str | None]
    salary: Mapped[euro]
    unpaid_wages: Mapped[euro]
    hired_day: Mapped[int | None]


class Proposal(Base):
    """An offer from one CEO to another. Nothing happens unless the recipient accepts it."""

    __tablename__ = "proposals"
    __table_args__ = (
        CheckConstraint("status in ('pending','accepted','rejected','expired','failed')", name="status"),
        Index("ix_proposals_world_resolved", "world_id", "resolved_day"),
    )
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    kind: Mapped[short]  # partnership | investment | acquisition
    from_company_id: Mapped[int] = fk("companies.id")
    to_company_id: Mapped[int] = fk("companies.id")
    amount: Mapped[euro]
    terms: Mapped[dict[str, Any]] = mapped_column(default=dict)
    message: Mapped[long]
    day: Mapped[int]
    status: Mapped[short] = mapped_column(default="pending")
    resolved_day: Mapped[int | None]


class Partnership(Base):
    __tablename__ = "partnerships"
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    company_a_id: Mapped[int] = fk("companies.id")
    company_b_id: Mapped[int] = fk("companies.id")
    kind: Mapped[short]  # co_marketing | joint_procurement
    start_day: Mapped[int]
    end_day: Mapped[int]


class Relationship(Base):
    __tablename__ = "relationships"
    __table_args__ = (UniqueConstraint("company_a_id", "company_b_id"), CheckConstraint("company_a_id < company_b_id", name="ordered"))
    id: Mapped[pk]
    world_id: Mapped[int] = fk("worlds.id")
    company_a_id: Mapped[int] = fk("companies.id", index=False)
    company_b_id: Mapped[int] = fk("companies.id")
    trust: Mapped[float] = mapped_column(default=50.0)
