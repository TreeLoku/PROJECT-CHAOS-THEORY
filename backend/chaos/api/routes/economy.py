"""Macro figures and markets."""

from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter
from sqlalchemy import and_, func, select

from ...models import (
    BankAccount,
    Brand,
    BrandDay,
    Company,
    EconomySnapshot,
    Employee,
    Market,
    MarketPrice,
    Product,
    Resource,
    Transaction,
)
from ...money import ZERO, money
from ..deps import Days, Db, LiveWorld, by_id, company_refs, counts, last_closed_day, sampling
from ..schemas import (
    BrandOut,
    EconomyHistory,
    EconomyOverview,
    MarketDay,
    MarketOut,
    MarketShareOut,
    Ref,
    ResourceOut,
    SnapshotOut,
)

router = APIRouter(prefix="/economy", tags=["economy"])


@router.get("/overview")
def get_overview(session: Db, world: LiveWorld) -> EconomyOverview:
    companies, active, valuation, capital = session.execute(
        select(
            func.count(Company.id),
            func.count(Company.id).filter(Company.status.in_(("active", "distressed"))),
            func.coalesce(func.sum(Company.valuation).filter(Company.status.in_(("active", "distressed"))), 0),
            func.coalesce(func.sum(BankAccount.balance), 0),
        )
        .outerjoin(BankAccount, BankAccount.entity_id == Company.entity_id)
        .where(Company.world_id == world.id)
    ).one()
    revenue, profit, gdp = session.execute(
        select(
            func.coalesce(func.sum(EconomySnapshot.company_revenue), 0),
            func.coalesce(func.sum(EconomySnapshot.company_profit), 0),
            func.coalesce(func.sum(EconomySnapshot.gdp), 0),
        ).where(EconomySnapshot.world_id == world.id)
    ).one()
    workers, jobless, wage = session.execute(
        select(
            func.count(), func.count().filter(Employee.status == "unemployed"),
            func.avg(Employee.salary).filter(Employee.status == "employed"),
        ).where(Employee.world_id == world.id)
    ).one()
    count, volume = session.execute(
        select(func.count(), func.coalesce(func.sum(Transaction.amount), 0))
        .where(Transaction.world_id == world.id, Transaction.day == world.day)
    ).one()
    recent = session.scalars(
        select(EconomySnapshot).where(EconomySnapshot.world_id == world.id).order_by(EconomySnapshot.day.desc()).limit(2)
    ).all()
    return EconomyOverview(
        day=world.day, companies=companies, active_companies=active, company_capital=capital,
        company_valuation=valuation, cumulative_revenue=revenue, cumulative_profit=profit, cumulative_gdp=gdp,
        money_supply=world.money_supply, unemployment=jobless / workers if workers else None,
        average_wage=wage.quantize(Decimal("0.01")) if wage is not None else None,
        transactions_today=count, transaction_volume_today=volume,
        latest=SnapshotOut.model_validate(recent[0]) if recent else None,
        previous=SnapshotOut.model_validate(recent[1]) if len(recent) > 1 else None,
    )


@router.get("/history")
def get_history(session: Db, world: LiveWorld, days: Days = 90) -> EconomyHistory:
    first, stride = sampling(last := last_closed_day(session, world.id) or 0, days)
    rows = session.scalars(
        select(EconomySnapshot)
        .where(
            EconomySnapshot.world_id == world.id, EconomySnapshot.day.between(first, last),
            (last - EconomySnapshot.day) % stride == 0,
        )
        .order_by(EconomySnapshot.day)
    )
    return EconomyHistory(stride=stride, days=[SnapshotOut.model_validate(r) for r in rows])


@router.get("/resources")
def get_resources(session: Db, world: LiveWorld) -> list[ResourceOut]:
    rows = session.scalars(select(Resource).where(Resource.world_id == world.id).order_by(Resource.id))
    return [ResourceOut.model_validate(r) for r in rows]


@router.get("/markets")
def get_markets(session: Db, world: LiveWorld) -> list[MarketOut]:
    last = last_closed_day(session, world.id) or 0
    history: dict[int, list[MarketDay]] = defaultdict(list)
    for row in session.scalars(
        select(MarketPrice).where(MarketPrice.world_id == world.id, MarketPrice.day.between(last - 29, last)).order_by(MarketPrice.day)
    ):
        history[row.market_id].append(MarketDay.model_validate(row))

    # Shares come from recorded sales. Incumbents hold no company, so the join leaves them out.
    sales: dict[int, list[tuple[int, Decimal, int]]] = defaultdict(list)
    for market_id, company_id, revenue, units in session.execute(
        select(
            Product.market_id, Product.company_id, func.sum(Transaction.amount),
            func.coalesce(func.sum(Transaction.quantity), 0),
        )
        .join(Product, Product.id == Transaction.product_id)
        .join(Company, Company.entity_id == Transaction.payee_entity_id)
        .where(Transaction.world_id == world.id, Transaction.day.between(world.day - 6, world.day))
        .group_by(Product.market_id, Product.company_id)
        .order_by(func.sum(Transaction.amount).desc())
    ):
        sales[market_id].append((company_id, revenue, int(units)))
    brands: dict[int, list[tuple[Brand, int, Decimal]]] = defaultdict(list)
    revenue_7d = func.coalesce(func.sum(BrandDay.revenue), ZERO)
    for brand, units, revenue in session.execute(
        select(Brand, func.coalesce(func.sum(BrandDay.units_sold), 0), revenue_7d)
        .outerjoin(BrandDay, and_(BrandDay.brand_id == Brand.id, BrandDay.day.between(last - 6, last)))
        .where(Brand.world_id == world.id)
        .group_by(Brand.id)
        .order_by(revenue_7d.desc(), Brand.id)
    ):
        brands[brand.market_id].append((brand, int(units), revenue))
    products = counts(
        session.execute(
            select(Product.market_id, func.count())
            .where(Product.world_id == world.id, Product.status == "active").group_by(Product.market_id)
        ).all()
    )
    markets = session.scalars(select(Market).where(Market.world_id == world.id).order_by(Market.id)).all()
    openers = by_id(session, Company, (m.opened_by_company_id for m in markets))
    refs = company_refs(session, world.id)
    result = []
    for m in markets:
        total = sum((revenue for _, revenue, _ in sales[m.id]), ZERO)
        opener = openers.get(m.opened_by_company_id)
        days = history[m.id]
        established = sum((d.incumbent_revenue for d in days if d.day > last - 7), ZERO)
        named = sum((revenue for _, _, revenue in brands[m.id]), ZERO)
        result.append(
            MarketOut(
                id=m.id, key=m.key, name=m.name, description=m.description, reference_price=m.reference_price,
                demand_index=m.demand_index, elasticity=m.elasticity, quality_weight=m.quality_weight,
                opened_day=m.opened_day, opened_by=Ref.model_validate(opener) if opener else None,
                active_products=products.get(m.id, 0), latest=days[-1] if days else None, history=days,
                shares=[
                    MarketShareOut(company=refs[c], revenue=revenue, units=units, share=float(revenue / total))
                    for c, revenue, units in sales[m.id]
                ],
                brands=[
                    BrandOut(
                        id=b.id, name=b.name, units=units, revenue=revenue,
                        price=money(float(m.reference_price) * world.price_level * b.price_factor),
                    )
                    for b, units, revenue in brands[m.id]
                ],
                other_brands_revenue=established - named,
            )
        )
    return result
