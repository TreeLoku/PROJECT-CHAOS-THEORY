"""Procurement and production. Runs at the end of step 10, once the day's decisions are in force."""

import math
from decimal import Decimal

from sqlalchemy import func, select

from ..ledger.service import Line, Movement
from ..models import Company, Product, Resource, Transaction
from ..money import ZERO, money
from .context import Context, take_from_stock

HOURS_PER_DAY = 8
REVIEW_DAYS = 7
TIERS = {
    # tier: (launch cost, base quality, labour multiplier, material multiplier)
    "economy": (Decimal(300), 38.0, 0.80, 0.80),
    "standard": (Decimal(700), 52.0, 1.00, 1.00),
    "premium": (Decimal(1500), 66.0, 1.30, 1.35),
}
STOCK_LIMIT_DAYS = 4


def material_price(ctx: Context, company: Company, supplier) -> tuple[Decimal, int]:
    """Unit price for this company at this supplier, and how many units the supplier can still deliver today."""
    resource = ctx.resources[supplier.resource_id]
    price = float(resource.price) * supplier.price_factor
    contract = next((c for c in ctx.contracts if c.company_id == company.id and c.supplier_id == supplier.id), None)
    if contract:
        price *= 1 - contract.discount_pct / 100
    if any(p.kind == "joint_procurement" and company.id in (p.company_a_id, p.company_b_id) for p in ctx.partnerships):
        price *= 0.95
    region = ctx.regions[supplier.region_id].key
    capacity = supplier.daily_capacity * ctx.effect("resource_supply", resource.key) * ctx.effect("supplier_region", region)
    return max(Decimal("0.01"), money(price)), max(0, int(capacity) - supplier.sold_today)


def buy_materials(ctx: Context, company: Company, resource: Resource, quantity: int, budget: Decimal, max_price: Decimal | None = None) -> int:
    """Buy from the cheapest suppliers first, within budget. Returns the units actually bought."""
    bought = 0
    offers = sorted(
        ((*material_price(ctx, company, s), s) for s in ctx.suppliers if s.resource_id == resource.id),
        key=lambda o: (o[0], o[2].id),
    )
    for price, available, supplier in offers:
        if max_price is not None and price > max_price:
            break
        units = min(quantity - bought, available, int(min(budget, ctx.cash(company)) / price))
        if units <= 0:
            continue
        cost = price * units
        ctx.ledger.post(
            "materials", f"{units} units of {resource.name} from {supplier.name}",
            [
                Line(company.entity_id, "inventory", cost), Line(company.entity_id, "cash", -cost),
                Line(supplier.entity_id, "cash", cost), Line(supplier.entity_id, "revenue", -cost),
            ],
            [Movement(company.entity_id, supplier.entity_id, cost, "materials", quantity=units)],
        )
        stock = ctx.stock(company.id, resource_id=resource.id)
        stock.quantity += units
        stock.total_cost += cost
        supplier.sold_today += units
        budget -= cost
        bought += units
    return bought


def review_contracts(ctx: Context) -> None:
    """A supplier ends a discount after a week in which the customer bought less than half of the promised volume."""
    for contract in list(ctx.contracts):
        if ctx.day - contract.start_day < REVIEW_DAYS:
            continue
        company = ctx.companies[contract.company_id]
        supplier = next(s for s in ctx.suppliers if s.id == contract.supplier_id)
        bought = ctx.session.scalar(
            select(func.coalesce(func.sum(Transaction.quantity), 0)).where(
                Transaction.payer_entity_id == company.entity_id, Transaction.payee_entity_id == supplier.entity_id,
                Transaction.kind == "materials", Transaction.day >= ctx.day - REVIEW_DAYS,
            )
        ) or 0
        if bought * 2 >= contract.daily_volume * REVIEW_DAYS:
            continue
        contract.end_day = ctx.day - 1
        ctx.contracts.remove(contract)
        ctx.event("contract_ended", "deal", f"{company.name} loses its supply contract for {ctx.resources[supplier.resource_id].name.lower()}",
                  f"{company.name} promised to buy {contract.daily_volume:,} units a day but bought {bought:,} in {REVIEW_DAYS} days.",
                  company=company, supplier_id=supplier.id)


def labour_hours(ctx: Context, company: Company) -> float:
    """Hours of output available today: the founder's own eight plus the production team, scaled by operations staff."""
    staff = ctx.staff[company.id]
    production = sum(e.productivity for e in staff if e.role == "production")
    operations = sum(e.productivity for e in staff if e.role == "operations")
    boost = 1 + min(0.35, 0.08 * operations)  # pays off once the production team is larger than about a dozen
    region = ctx.regions[company.home_region_id].key if company.home_region_id else None
    return HOURS_PER_DAY * (1 + production) * boost * ctx.effect("region_productivity", region)


def unit_labour(market, product: Product) -> float:
    return market.labour_hours * TIERS[product.tier][2]


def unit_material_cost(ctx: Context, market, tier: str) -> float:
    return sum(float(ctx.resource_by_key[k].price) * q for k, q in market.recipe.items()) * TIERS[tier][3]


def material_need(per_unit, tier: str) -> Decimal:
    """Units of one material per unit of product."""
    # Exact on purpose: in floats 3 x 0.8 is slightly more than 2.4, which costs a finished unit.
    return Decimal(str(per_unit)) * Decimal(str(TIERS[tier][3]))


def run_production(ctx: Context) -> None:
    for company in ctx.live_companies:
        products = ctx.products_of(company.id)
        for p in products:
            p.sold_today = p.produced_today = p.unmet_demand = 0
        plans = []
        for p in products:
            stock = ctx.stock(company.id, product_id=p.id).quantity
            wanted = max(0, min(p.production_target, p.production_target * STOCK_LIMIT_DAYS - stock))
            if wanted:
                plans.append((p, ctx.markets[p.market_id], wanted))
        needed = sum(wanted * unit_labour(m, p) for p, m, wanted in plans)
        if not needed:
            continue
        share = min(1.0, labour_hours(ctx, company) / needed)
        # Keep today's payroll in the bank: materials are bought only with what is left.
        payroll = sum((e.salary for e in ctx.staff[company.id]), ZERO)
        for product, market, wanted in plans:
            # Rounding with a seeded draw keeps slow, expensive goods (less than one unit a day) in production.
            exact = wanted * share
            units = int(exact) + (1 if ctx.rng("rounding", product.name, company.name).random() < exact % 1 else 0)
            if units:
                _produce(ctx, company, product, market, units, payroll)


def _produce(ctx: Context, company: Company, product: Product, market, units: int, reserve: Decimal) -> None:
    for key, per_unit in sorted(market.recipe.items()):
        resource = ctx.resource_by_key[key]
        stock = ctx.stock(company.id, resource_id=resource.id)
        need = material_need(per_unit, product.tier)
        required = math.ceil(units * need)
        if stock.quantity < required:
            buy_materials(ctx, company, resource, required - stock.quantity, max(ZERO, ctx.cash(company) - reserve))
        units = min(units, int(stock.quantity // need))
    if units <= 0:
        return
    cost = ZERO
    for key, per_unit in sorted(market.recipe.items()):
        stock = ctx.stock(company.id, resource_id=ctx.resource_by_key[key].id)
        cost += take_from_stock(stock, min(stock.quantity, math.ceil(units * material_need(per_unit, product.tier))))
    finished = ctx.stock(company.id, product_id=product.id)
    finished.quantity += units
    finished.total_cost += cost  # value moves from materials to finished goods inside the same inventory account
    product.produced_today = units


def discard_perishables(ctx: Context) -> None:
    """Unsold services and tickets cannot be kept for tomorrow."""
    for p in ctx.products.values():
        if ctx.markets[p.market_id].perishable:
            write_off_stock(ctx, ctx.companies[p.company_id], ctx.stock(p.company_id, product_id=p.id), f"Expired {p.name}")


def write_off_stock(ctx: Context, company: Company, row, description: str) -> None:
    cost = take_from_stock(row, row.quantity) if row.quantity else ZERO
    if cost:
        ctx.ledger.post("write_off", description, [Line(company.entity_id, "losses", cost), Line(company.entity_id, "inventory", -cost)])
