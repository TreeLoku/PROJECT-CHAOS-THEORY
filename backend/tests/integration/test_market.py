"""Production and shopping, driven directly: goods and money are conserved whatever the companies charge."""

from decimal import Decimal

import pytest
from sqlalchemy import func, select

from chaos.db import transaction
from chaos.engine.context import Context, take_from_stock
from chaos.engine.economy import calculate_demand, update_conditions, update_markets
from chaos.engine.production import buy_materials, discard_perishables, run_production
from chaos.engine.shopping import process_purchases
from chaos.ledger.service import reconcile
from chaos.models import Company, CompanyRegion, Inventory, Market, Product, Region, Transaction, World
from chaos.world.genesis import SHOPPING_HOURS, create_world

D = Decimal


def add_product(session, world_id, *, index=0, market="food", price="12.00", target=20, tier="standard", quality=60.0):
    """A company that is open for business in every region."""
    company = session.scalars(select(Company).where(Company.world_id == world_id).order_by(Company.id).offset(index).limit(1)).one()
    regions = session.scalars(select(Region).where(Region.world_id == world_id).order_by(Region.id)).all()
    company.established, company.home_region_id, company.awareness = True, regions[0].id, 60.0
    session.add_all(CompanyRegion(company_id=company.id, region_id=r.id, opened_day=1) for r in regions)
    category = session.scalars(select(Market).where(Market.world_id == world_id, Market.key == market)).one()
    product = Product(
        world_id=world_id, company_id=company.id, market_id=category.id, name=f"Test {market} {index}", description="",
        tier=tier, price=D(price), quality=quality, production_target=target, launched_day=1,
    )
    session.add(product)
    session.flush()
    return company, product


def play_day(session, world_id, day=1):
    """Morning, production and every shopping hour of one day, each hour as its own tick."""
    world = session.get_one(World, world_id)
    for hour in (0, 6, *SHOPPING_HOURS):
        ctx = Context(session, world, (day - 1) * 24 + hour)
        if hour == 0:
            update_conditions(ctx)
            calculate_demand(ctx)
            update_markets(ctx)
        elif hour == 6:
            run_production(ctx)
        else:
            process_purchases(ctx)
        ctx.ledger.flush()
        session.flush()


def sales(session, product):
    return session.execute(
        select(func.coalesce(func.sum(Transaction.quantity), 0), func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.kind == "sale", Transaction.product_id == product.id
        )
    ).one()


def stock(session, product):
    return session.scalar(select(Inventory.quantity).where(Inventory.product_id == product.id)) or 0


def test_what_is_made_is_either_sold_or_still_on_the_shelf(session, world_id):
    _, product = add_product(session, world_id, target=40)
    play_day(session, world_id)
    units, revenue = sales(session, product)
    assert product.produced_today > 0 and units > 0
    assert units + stock(session, product) == product.produced_today
    assert units == product.units_sold == product.sold_today
    assert revenue == product.price * units
    assert reconcile(session, world_id) == []


def test_a_popular_product_cannot_be_oversold(session, world_id):
    _, product = add_product(session, world_id, price="0.01", target=3, quality=100.0)
    play_day(session, world_id)
    assert sales(session, product)[0] <= product.produced_today <= 4
    assert stock(session, product) >= 0
    assert product.unmet_demand > 0
    assert reconcile(session, world_id) == []


@pytest.mark.parametrize("price", ["0.01", "100000000.00"])
def test_absurd_prices_do_not_break_the_day(session, world_id, price):
    _, product = add_product(session, world_id, price=price)
    play_day(session, world_id)
    assert reconcile(session, world_id) == []
    if price != "0.01":
        assert sales(session, product)[0] == 0


def test_cheaper_wins_more_customers(session, world_id):
    _, cheap = add_product(session, world_id, index=0, price="11.00", target=200)
    _, dear = add_product(session, world_id, index=1, price="22.00", target=200)
    for day in range(1, 6):
        play_day(session, world_id, day)
    assert sales(session, cheap)[0] > sales(session, dear)[0]


def test_materials_are_paid_for_and_never_exceed_the_budget(session, world_id):
    company, _ = add_product(session, world_id, target=0)
    ctx = Context(session, session.get_one(World, world_id), 6)
    before = ctx.cash(company)
    metals = ctx.resource_by_key["metals"]
    bought = buy_materials(ctx, company, metals, 1_000_000, D("500.00"))
    spent = before - ctx.cash(company)
    row = ctx.stock(company.id, resource_id=metals.id)
    assert 0 < bought == row.quantity and D(0) < spent == row.total_cost <= D("500.00")
    ctx.ledger.flush()
    session.flush()
    assert reconcile(session, world_id) == []


def test_a_company_without_money_makes_nothing_that_needs_materials(session, world_id):
    company, product = add_product(session, world_id, market="mobility", price="780.00")
    ctx = Context(session, session.get_one(World, world_id), 6)
    ctx.pay(company.entity_id, ctx.general, ctx.cash(company), "marketing", "revenue", "marketing", "All in")
    run_production(ctx)
    assert product.produced_today == 0


def test_unsold_services_expire(session, world_id):
    _, product = add_product(session, world_id, market="software", price="100000.00", target=5)
    ctx = Context(session, session.get_one(World, world_id), 6)
    run_production(ctx)
    assert product.produced_today > 0
    discard_perishables(ctx)
    ctx.ledger.flush()
    session.flush()
    assert stock(session, product) == 0
    assert reconcile(session, world_id) == []


def test_stock_value_is_never_lost_to_rounding():
    row = Inventory(company_id=1, quantity=7, total_cost=D("10.00"))
    taken = sum((take_from_stock(row, 1) for _ in range(7)), D(0))
    assert (row.quantity, row.total_cost, taken) == (0, D(0), D("10.00"))
    with pytest.raises(ValueError):
        take_from_stock(row, 1)


def test_the_same_seed_gives_the_same_days(database):
    """Two worlds with one seed stay identical, although their database ids differ."""
    with transaction() as s:
        worlds = [create_world(s, seed=21, population=60).id for _ in range(2)]
        results = []
        for world_id in worlds:
            _, a = add_product(s, world_id, index=0, price="13.00", target=30)
            _, b = add_product(s, world_id, index=1, market="fashion", price="50.00", target=6)
            for day in range(1, 4):
                play_day(s, world_id, day)
            world = s.get_one(World, world_id)
            results.append([(p.units_sold, p.rating, p.unmet_demand) for p in (a, b)] + [world.price_level, world.confidence])
    assert results[0] == results[1]
