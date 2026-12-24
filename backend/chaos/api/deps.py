"""Request dependencies and the queries several routes share."""

from collections.abc import Iterable, Iterator
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Path, Query
from sqlalchemy import RowMapping, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from ..agents.minds import Mind
from ..db import session_factory
from ..models import (
    BankAccount,
    Ceo,
    Company,
    CompanyFinance,
    EconomySnapshot,
    Employee,
    Market,
    Product,
    Region,
    World,
)
from ..money import ZERO
from ..world.genesis import live_world
from .schemas import CeoRef, CompanyRef, CompanySummary, FinanceDay, MarketRef, Ref, RegionRef

MAX_POINTS = 400


def get_session() -> Iterator[Session]:
    """A read-only transaction with one consistent view of the world for the whole request."""
    with session_factory()() as session:
        session.connection(execution_options={"isolation_level": "REPEATABLE READ", "postgresql_readonly": True})
        yield session


Db = Annotated[Session, Depends(get_session)]


def get_world(session: Db) -> World:
    world = live_world(session)
    if world is None:
        raise HTTPException(404, "No world exists yet.")
    return world


LiveWorld = Annotated[World, Depends(get_world)]
Limit = Annotated[int, Query(ge=1, le=200)]
Before = Annotated[int | None, Query(ge=1, le=2**62, description="Return items older than this id")]
Days = Annotated[int, Query(ge=1, le=5000, description="How many days back from the last closed day")]
Id = Annotated[int, Query(ge=1, le=2**62)]
PathId = Annotated[int, Path(ge=1, le=2**62)]
Keyword = Annotated[str | None, Query(max_length=120, pattern=r"^[^\x00]*$", description="An exact key")]


def last_closed_day(session: Session, world_id: int) -> int | None:
    return session.scalar(select(func.max(EconomySnapshot.day)).where(EconomySnapshot.world_id == world_id))


def sampling(last_day: int, days: int) -> tuple[int, int]:
    """First day and step between points, so that no series exceeds MAX_POINTS and the last day is included.

    Never a whole number of weeks: taxes and dividends fall on fixed days of a 7-day cycle, so such a series would show
    only tax days, or none at all.
    """
    first = max(1, last_day - days + 1)
    stride = max(1, -(-(last_day - first + 1) // MAX_POINTS))
    return first, stride if stride % 7 else stride + 1


def by_id(session: Session, model: Any, ids: Iterable[int | None]) -> dict[int | None, Any]:
    wanted = {i for i in ids if i is not None}
    return {row.id: row for row in session.scalars(select(model).where(model.id.in_(wanted)))} if wanted else {}


def company_of(session: Session, world: World, company_id: int) -> Company:
    company = session.scalar(select(Company).where(Company.id == company_id, Company.world_id == world.id))
    if company is None:
        raise HTTPException(404, "No such company.")
    return company


def company_refs(session: Session, world_id: int) -> dict[int, CompanyRef]:
    rows = session.scalars(select(Company).where(Company.world_id == world_id))
    return {c.id: CompanyRef.model_validate(c) for c in rows}


def _totals(session: Session, world_id: int, since: int) -> dict[int, RowMapping]:
    recent = CompanyFinance.day >= since
    rows = session.execute(
        select(
            CompanyFinance.company_id,
            func.sum(CompanyFinance.revenue).label("revenue"),
            func.sum(CompanyFinance.net_profit).label("profit"),
            func.sum(CompanyFinance.units_sold).label("units"),
            func.coalesce(func.sum(CompanyFinance.revenue).filter(recent), 0).label("revenue_7d"),
            func.coalesce(func.sum(CompanyFinance.net_profit).filter(recent), 0).label("profit_7d"),
        )
        .where(CompanyFinance.world_id == world_id)
        .group_by(CompanyFinance.company_id)
    )
    return {row["company_id"]: row for row in rows.mappings()}


def operating(session: Session, world: World) -> set[int]:
    return set(session.scalars(select(Company.id).where(Company.world_id == world.id, Company.status.in_(("active", "distressed")))))


def mind_of(stored: dict[str, Any], company_id: int, open_companies: set[int]) -> Mind | None:
    """A company can close in the night, after its private day was planned. That CEO, or a guest from there, no longer shows up."""
    if not stored:
        return None
    mind = Mind.model_validate(stored)
    mind.today = [o for o in mind.today if company_id in open_companies and (o.with_company_id is None or o.with_company_id in open_companies)]
    return mind


def counts(rows: Iterable[Any]) -> dict[Any, int]:
    return {key: number for key, number in rows}


def company_summaries(session: Session, world: World, company_id: int | None = None) -> list[CompanySummary]:
    query = (
        select(Company, Ceo, func.coalesce(BankAccount.balance, ZERO))
        .join(Ceo, Ceo.id == Company.ceo_id)
        .outerjoin(BankAccount, BankAccount.entity_id == Company.entity_id)
        .where(Company.world_id == world.id)
        .order_by(Company.id)
    )
    if company_id is not None:
        query = query.where(Company.id == company_id)
    rows = session.execute(query).all()
    closed = last_closed_day(session, world.id) or 0
    totals = _totals(session, world.id, closed - 6)
    latest = {
        f.company_id: f
        for f in session.scalars(
            select(CompanyFinance)
            .where(CompanyFinance.world_id == world.id)
            .ext(distinct_on(CompanyFinance.company_id))
            .order_by(CompanyFinance.company_id, CompanyFinance.day.desc())
        )
    }
    headcount = counts(
        session.execute(
            select(Employee.company_id, func.count()).where(Employee.world_id == world.id, Employee.company_id.is_not(None)).group_by(Employee.company_id)
        ).all()
    )
    products = {
        r.company_id: r
        for r in session.execute(
            select(
                Product.company_id,
                func.count().filter(Product.status == "active").label("active"),
            )
            .where(Product.world_id == world.id)
            .group_by(Product.company_id)
        )
    }
    regions = by_id(session, Region, (c.home_region_id for c, *_ in rows))
    markets = by_id(session, Market, (c.focus_market_id for c, *_ in rows))
    owners = by_id(session, Company, (c.acquired_by_company_id for c, *_ in rows))
    result = []
    for company, ceo, cash in rows:
        total, statement, stock = totals.get(company.id), latest.get(company.id), products.get(company.id)
        region, market = regions.get(company.home_region_id), markets.get(company.focus_market_id)
        owner = owners.get(company.acquired_by_company_id)
        result.append(
            CompanySummary(
                id=company.id, name=company.name, status=company.status, ceo=CeoRef.model_validate(ceo),
                established=company.established, mission=company.mission,
                home_region=RegionRef.model_validate(region) if region else None,
                focus_market=MarketRef.model_validate(market) if market else None,
                founded_day=company.founded_day, closed_day=company.closed_day,
                acquired_by=Ref.model_validate(owner) if owner else None,
                reputation=company.reputation, awareness=company.awareness, satisfaction=company.satisfaction,
                innovation=company.innovation, valuation=company.valuation, cash=cash,
                headcount=headcount.get(company.id, 0),
                active_products=stock.active if stock else 0, units_sold=total["units"] if total else 0,
                revenue_7d=total["revenue_7d"] if total else ZERO, profit_7d=total["profit_7d"] if total else ZERO,
                revenue_total=total["revenue"] if total else ZERO, profit_total=total["profit"] if total else ZERO,
                # A company that closed has no share of today's market, whatever its last statement says.
                market_share=statement.market_share if statement and statement.day == closed else None,
                last_statement=FinanceDay.model_validate(statement) if statement else None,
            )
        )
    return result
