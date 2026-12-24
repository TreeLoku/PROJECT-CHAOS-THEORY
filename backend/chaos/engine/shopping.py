"""Step 11: consumers shop. Each household visits the market once a day at its own hour.

For every category a household picks between the products sold in its region and the established brands.
The choice is a seeded multinomial logit over price, quality, reputation, awareness and loyalty (docs/ECONOMY_RULES.md).
Money, stock, ratings and loyalty all change here, and only here, as a result of a sale."""

import math
import random
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select

from ..ledger.service import Line, Movement
from ..models import Brand, BrandDay, Company, Customer, MarketPrice, Product
from ..money import ZERO, money
from .context import Context, take_from_stock
from .economy import ESSENTIALS_SHARE

INCUMBENT_APPEAL = 0.55
MAX_UNITS = 12


def appeal(product: Product, company: Company, market, customer: Customer, price_level: float) -> float:
    """How attractive a product is to a household. Higher is better; the incumbent scores INCUMBENT_APPEAL."""
    relative_price = float(product.price) / (float(market.reference_price) * price_level)
    return (
        -market.elasticity * customer.price_sensitivity * math.log(relative_price)
        + market.quality_weight * customer.quality_sensitivity * (product.quality - 50) / 22
        + 0.9 * (company.reputation - 50) / 50
        + 2.2 * company.awareness / 100 - 1.0
        + 1.1 * customer.brand_loyalty.get(str(company.id), 0.0)
    )


def incumbent_appeal(market, day: int) -> float:
    """New categories have no established brands yet; incumbents move in over sixty days."""
    if market.opened_day == 0:
        return INCUMBENT_APPEAL
    return -1.2 + (INCUMBENT_APPEAL + 1.2) * min(1.0, (day - market.opened_day) / 60)


def choose_brand(brands: list[Brand], customer: Customer, rng: random.Random) -> Brand | None:
    """Popular brands sell most; careful spenders lean to the cheaper ones and demanding households to the dearer ones."""
    if not brands:
        return None
    lean = customer.quality_sensitivity - customer.price_sensitivity
    return rng.choices(brands, [b.popularity * b.price_factor ** (2 * lean) for b in brands])[0]


def purchase_satisfaction(product: Product, market, customer: Customer, price_level: float) -> float:
    relative_price = float(product.price) / (float(market.reference_price) * price_level)
    score = 58 + 0.9 * (product.quality - 50) * customer.quality_sensitivity - 28 * math.log(relative_price) * customer.price_sensitivity
    return min(100.0, max(0.0, score))


def process_purchases(ctx: Context) -> None:
    customers = list(
        ctx.session.scalars(
            select(Customer)
            .where(Customer.world_id == ctx.world.id, Customer.shopping_hour == ctx.hour, Customer.budget_today > 0)
            .order_by(Customer.id)
        )
    )
    if not customers:
        return
    rng = ctx.rng("shopping")
    rng.shuffle(customers)
    level = ctx.world.price_level
    live = {c.id: c for c in ctx.live_companies}
    shelves: dict[tuple[int, int], list[Product]] = defaultdict(list)
    for p in ctx.products.values():
        if p.company_id in live:
            for region_id in ctx.company_regions[p.company_id]:
                shelves[p.market_id, region_id].append(p)
    remaining: dict[int, int] = {p.id: ctx.stock(p.company_id, product_id=p.id).quantity for p in ctx.products.values()}
    baskets: dict[int, list[tuple[Customer, int, Decimal]]] = defaultdict(list)
    incumbent: list[tuple[Customer, Decimal]] = []
    incumbent_by_market: dict[int, Decimal] = defaultdict(lambda: ZERO)
    brand_sales: dict[int, tuple[int, Decimal]] = defaultdict(lambda: (0, ZERO))

    for customer in customers:
        cash = ctx.ledger.cash(customer.entity_id)
        budget = min(customer.budget_today, cash)
        essentials: Decimal = money(budget * Decimal(str(ESSENTIALS_SHARE)))
        spent_with_incumbents: Decimal = essentials
        left: Decimal = cash - essentials
        for market in ctx.markets.values():
            wallet = float(budget) * (1 - ESSENTIALS_SHARE) * market.budget_weight * market.demand_index
            wallet *= customer.preferences.get(market.key, 1.0)
            options = shelves.get((market.id, customer.region_id), [])
            scores = {p.id: math.exp(appeal(p, live[p.company_id], market, customer, level)) for p in options}
            while True:
                total = math.exp(incumbent_appeal(market, ctx.day)) + sum(scores[p.id] for p in options)
                pick = rng.random() * total
                choice = None
                for p in options:
                    pick -= scores[p.id]
                    if pick < 0:
                        choice = p
                        break
                brand = None if choice else choose_brand(ctx.brands[market.id], customer, rng)
                price: Decimal = choice.price if choice else ctx.brand_price(market, brand)
                wanted = wallet / float(price)
                quantity = min(MAX_UNITS, int(wanted) + (1 if rng.random() < wanted % 1 else 0))
                if choice is None or remaining[choice.id] >= max(quantity, 1):
                    break
                # Sold out: the shopper leaves the shelf and chooses again among what is left.
                choice.unmet_demand += quantity
                options = [p for p in options if p.id != choice.id]
            quantity = min(quantity, int(left / price))
            if quantity <= 0:
                continue
            cost: Decimal = money(price * quantity)
            left -= cost
            if choice is None:
                spent_with_incumbents += cost
                incumbent_by_market[market.id] += cost
                if brand:
                    units, revenue = brand_sales[brand.id]
                    brand_sales[brand.id] = (units + quantity, revenue + cost)
                continue
            remaining[choice.id] -= quantity
            baskets[choice.id].append((customer, quantity, cost))
            _remember(customer, live[choice.company_id], choice, market, level)
        if spent_with_incumbents > 0:
            incumbent.append((customer, spent_with_incumbents))

    for product_id, basket in sorted(baskets.items()):
        _record_sales(ctx, ctx.products[product_id], live[ctx.products[product_id].company_id], basket)
    if incumbent:
        turnover = sum((a for _, a in incumbent), ZERO)
        lines = [Line(ctx.general, "cash", turnover), Line(ctx.general, "revenue", -turnover)]
        for customer, amount in incumbent:
            lines += [Line(customer.entity_id, "consumption", amount), Line(customer.entity_id, "cash", -amount)]
        ctx.ledger.post(
            "incumbent_purchase", "Household spending with established brands", lines,
            [Movement(c.entity_id, ctx.general, a, "incumbent_purchase", region_id=c.region_id) for c, a in incumbent],
        )
        rows = ctx.session.scalars(
            select(MarketPrice).where(MarketPrice.world_id == ctx.world.id, MarketPrice.day == ctx.day)
        )
        for row in rows:
            row.incumbent_revenue += incumbent_by_market[row.market_id]
        _record_brand_sales(ctx, brand_sales)


def _record_brand_sales(ctx: Context, sales: dict[int, tuple[int, Decimal]]) -> None:
    today = {b.brand_id: b for b in ctx.session.scalars(
        select(BrandDay).where(BrandDay.world_id == ctx.world.id, BrandDay.day == ctx.day))}
    for brand_id, (units, revenue) in sorted(sales.items()):
        if row := today.get(brand_id):
            row.units_sold += units
            row.revenue += revenue
        else:
            ctx.session.add(BrandDay(world_id=ctx.world.id, brand_id=brand_id, day=ctx.day, units_sold=units, revenue=revenue))


def _remember(customer: Customer, company: Company, product: Product, market, level: float) -> None:
    score = purchase_satisfaction(product, market, customer, level)
    customer.satisfaction = round(0.85 * customer.satisfaction + 0.15 * score, 2)
    loyalty = customer.brand_loyalty.get(str(company.id), 0.0)
    loyalty = min(1.0, max(0.0, loyalty + 0.18 * (score - 50) / 50))
    customer.brand_loyalty = {**customer.brand_loyalty, str(company.id): round(loyalty, 3)}
    company.satisfaction = round(0.985 * company.satisfaction + 0.015 * score, 3)
    stars = 1 + 4 * score / 100
    product.rating = round((product.rating * product.rating_count + stars) / (product.rating_count + 1), 4)
    product.rating_count += 1


def _record_sales(ctx: Context, product: Product, company: Company, basket: list[tuple[Customer, int, Decimal]]) -> None:
    units = sum(q for _, q, _ in basket)
    gross = sum((c for _, _, c in basket), ZERO)
    rate = ctx.world.sales_tax_rate
    tax = money(gross * rate / (1 + rate))  # shelf prices include sales tax
    cost = take_from_stock(ctx.stock(company.id, product_id=product.id), units)
    seller = company.entity_id
    lines = [
        Line(seller, "cash", gross), Line(seller, "revenue", tax - gross), Line(seller, "tax_payable", -tax),
        Line(seller, "cost_of_goods", cost), Line(seller, "inventory", -cost),
    ]
    movements = []
    for customer, quantity, amount in basket:
        lines += [Line(customer.entity_id, "consumption", amount), Line(customer.entity_id, "cash", -amount)]
        movements.append(
            Movement(customer.entity_id, seller, amount, "sale", product_id=product.id, market_id=product.market_id,
                     region_id=customer.region_id, quantity=quantity)
        )
    ctx.ledger.post("sale", f"{units} x {product.name}", lines, movements)
    product.units_sold += units
    product.sold_today += units
