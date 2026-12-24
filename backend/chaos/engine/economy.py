"""Steps 2 to 5: world events, economic conditions, consumer demand and market conditions."""

import math
from decimal import Decimal

from sqlalchemy import func, select, update

from ..models import Customer, EconomySnapshot, Employee, Event, Market, MarketPrice, Proposal
from ..money import money
from .context import Context

EVENT_PROBABILITY = 0.17
ESSENTIALS_SHARE = 0.45  # housing, utilities and other spending the twelve companies cannot compete for


def generate_world_events(ctx: Context) -> None:
    rng = ctx.rng("world-event")
    if ctx.day < 4 or rng.random() > EVENT_PROBABILITY:
        return
    running = {e.kind for e in ctx.active_world_events}
    candidates = [(kind, weight) for kind, weight, _ in EVENT_KINDS if kind not in running]
    if len(running) >= 4 or not candidates:
        return
    kind = rng.choices([k for k, _ in candidates], [w for _, w in candidates])[0]
    next(build for k, _, build in EVENT_KINDS if k == kind)(ctx, rng)
    ctx.__dict__.pop("active_world_events", None)


def _world_event(ctx: Context, kind: str, title: str, description: str, days: int, effects: dict, **refs: int) -> Event:
    return ctx.event(
        kind, "world", title, description, major=True, end_day=ctx.day + days - 1, effects=effects, duration_days=days,
        **refs,  # type: ignore[arg-type]
    )


def _recession(ctx, rng):
    depth, days = rng.uniform(0.78, 0.90), rng.randint(12, 25)
    _world_event(ctx, "recession", "Novara slips into recession",
                 f"Household spending is expected to fall by {1 - depth:.0%} for about {days} days.", days, {"spending": {"*": round(depth, 3)}})


def _boom(ctx, rng):
    lift, days = rng.uniform(1.08, 1.18), rng.randint(8, 18)
    _world_event(ctx, "boom", "Consumers open their wallets",
                 f"Rising optimism lifts household spending by {lift - 1:.0%} for about {days} days.", days, {"spending": {"*": round(lift, 3)}})


def _inflation(ctx, rng):
    pace, days = rng.uniform(0.002, 0.005), rng.randint(10, 20)
    _world_event(ctx, "inflation", "Prices climb across Novara",
                 f"Incumbent prices and material costs rise by about {pace:.1%} a day for {days} days.", days, {"inflation_pace": {"*": 1 + round(pace, 4)}})


def _shortage(ctx, rng):
    r = rng.choice(list(ctx.resources.values()))
    price, supply, days = rng.uniform(1.35, 1.9), rng.uniform(0.35, 0.65), rng.randint(6, 14)
    _world_event(ctx, "shortage", f"{r.name} in short supply",
                 f"Suppliers cut {r.name.lower()} deliveries by {1 - supply:.0%} and prices head {price - 1:.0%} higher.", days,
                 {"resource_price": {r.key: round(price, 3)}, "resource_supply": {r.key: round(supply, 3)}})


def _glut(ctx, rng):
    r = rng.choice(list(ctx.resources.values()))
    price, days = rng.uniform(0.6, 0.8), rng.randint(6, 14)
    _world_event(ctx, "glut", f"{r.name} prices tumble",
                 f"Oversupply pushes {r.name.lower()} prices down by {1 - price:.0%}.", days, {"resource_price": {r.key: round(price, 3)}})


def _technology(ctx, rng):
    m = rng.choice(list(ctx.markets.values()))
    gain, days = rng.uniform(0.08, 0.16), rng.randint(15, 30)
    m.labour_hours = round(m.labour_hours * (1 - gain), 3)
    _world_event(ctx, "technology", f"Breakthrough speeds up {m.name.lower()}",
                 f"A new technique permanently cuts the labour needed per unit by {gain:.0%} and draws curious buyers.", days,
                 {"market_demand": {m.key: 1.12}}, market_id=m.id)


def _preference(ctx, rng):
    up, down = rng.sample(list(ctx.markets.values()), 2)
    shift = rng.uniform(0.12, 0.25)
    moved = down.budget_weight * shift
    up.budget_weight, down.budget_weight = round(up.budget_weight + moved, 5), round(down.budget_weight - moved, 5)
    _world_event(ctx, "preference_shift", f"Tastes shift from {down.name.lower()} to {up.name.lower()}",
                 f"Households permanently move {shift:.0%} of their {down.name.lower()} budget to {up.name.lower()}.", 10, {}, market_id=up.id)


def _disruption(ctx, rng):
    r = rng.choice(list(ctx.regions.values()))
    supply, days = rng.uniform(0.4, 0.7), rng.randint(4, 9)
    affected = sorted({ctx.resources[s.resource_id].key for s in ctx.suppliers if s.region_id == r.id})
    _world_event(ctx, "supply_disruption", f"Logistics breakdown in {r.name}",
                 f"Blocked routes cut supplier deliveries from {r.city} by {1 - supply:.0%}.", days,
                 {"supplier_region": {r.key: round(supply, 3)}, "resource_price": {k: 1.12 for k in affected}}, region_id=r.id)


def _disaster(ctx, rng):
    r = rng.choice(list(ctx.regions.values()))
    what = {"solhaven": "Coastal storm", "kessler": "Flash floods", "ironvale": "Foundry-belt fire",
            "meridia": "Drought", "northreach": "Blizzard"}.get(r.key, "Storm")
    demand, days = rng.uniform(0.55, 0.8), rng.randint(4, 9)
    _world_event(ctx, "disaster", f"{what} hits {r.name}",
                 f"Shopping in {r.city} drops by {1 - demand:.0%} and workplaces there run slower.", days,
                 {"region_demand": {r.key: round(demand, 3)}, "region_productivity": {r.key: 0.8}}, region_id=r.id)


def _tax(ctx, rng):
    w = ctx.world
    which = rng.choice(["sales_tax_rate", "corporate_tax_rate"])
    low, high = (Decimal("0.05"), Decimal("0.12")) if which == "sales_tax_rate" else (Decimal("0.12"), Decimal("0.30"))
    old = getattr(w, which)
    new = min(high, max(low, old + Decimal(rng.choice([-2, -1, 1, 2])) / 100))
    if new == old:
        new = old - Decimal("0.01") if old >= high else old + Decimal("0.01")
    setattr(w, which, new)
    label = "sales tax" if which == "sales_tax_rate" else "corporate tax"
    ctx.event("tax_change", "world", f"Government {'raises' if new > old else 'cuts'} {label} to {new:.0%}",
              f"The rate moves from {old:.0%} to {new:.0%}, effective today.", major=True, end_day=ctx.day + 6,
              effects={}, tax=which, old=str(old), new=str(new))


def _rate(ctx, rng):
    w = ctx.world
    old = w.base_interest_rate
    new = min(Decimal("0.0016"), max(Decimal("0.0002"), old + Decimal(rng.choice([-2, 2, 3])) / 10000))
    if new == old:
        return _boom(ctx, rng)
    w.base_interest_rate = new
    ctx.event("interest_rate", "world", f"Bank of Novara {'raises' if new > old else 'lowers'} its base rate",
              f"New loans now start from {new:.2%} a day, from {old:.2%}.", major=True, end_day=ctx.day + 6, effects={},
              old=str(old), new=str(new))


def _spike(ctx, rng):
    m = rng.choice(list(ctx.markets.values()))
    lift, days = rng.uniform(1.4, 2.1), rng.randint(4, 10)
    _world_event(ctx, "demand_spike", f"Sudden rush for {m.name.lower()}",
                 f"Demand jumps by {lift - 1:.0%} for about {days} days.", days, {"market_demand": {m.key: round(lift, 3)}}, market_id=m.id)


def _opportunity(ctx, rng):
    m = rng.choice(sorted(ctx.markets.values(), key=lambda m: m.budget_weight)[:5])
    lift = rng.uniform(0.3, 0.6)
    m.budget_weight = round(m.budget_weight * (1 + lift), 5)
    _world_event(ctx, "opportunity", f"{m.name} enters the mainstream",
                 f"Households permanently spend {lift:.0%} more on {m.name.lower()}.", 10, {}, market_id=m.id)


EVENT_KINDS = [
    ("recession", 6, _recession), ("boom", 7, _boom), ("inflation", 6, _inflation), ("shortage", 11, _shortage),
    ("glut", 8, _glut), ("technology", 8, _technology), ("preference_shift", 9, _preference),
    ("supply_disruption", 9, _disruption), ("disaster", 7, _disaster), ("tax_change", 6, _tax),
    ("interest_rate", 7, _rate), ("demand_spike", 12, _spike), ("opportunity", 7, _opportunity),
]


def update_conditions(ctx: Context) -> None:
    """Step 3. Price level, consumer confidence, resource prices and wage expectations."""
    w, rng = ctx.world, ctx.rng("conditions")
    pace = ctx.effect("inflation_pace")
    w.price_level = round(w.price_level * pace * (1 + 0.0001), 6)
    last = ctx.session.scalar(
        select(EconomySnapshot).where(EconomySnapshot.world_id == w.id).order_by(EconomySnapshot.day.desc()).limit(1)
    )
    slack = (last.unemployment - 0.08) if last else 0.0
    target = 1.0 - 0.8 * slack
    w.confidence = round(min(1.25, max(0.7, w.confidence + 0.15 * (target - w.confidence) + rng.gauss(0, 0.008))), 4)
    capacity = {r.id: sum(s.daily_capacity for s in ctx.suppliers if s.resource_id == r.id) for r in ctx.resources.values()}
    sold = {r.id: sum(s.sold_today for s in ctx.suppliers if s.resource_id == r.id) for r in ctx.resources.values()}
    for r in ctx.resources.values():
        r.demand_ema = round(0.8 * r.demand_ema + 0.2 * sold[r.id], 3)
        pressure = 1 + 0.6 * max(0.0, r.demand_ema / max(capacity[r.id], 1) - 0.25)
        goal = float(r.base_price) * w.price_level * pressure * ctx.effect("resource_price", r.key)
        price = float(r.price)
        r.price = max(Decimal("0.10"), money(price + 0.35 * (goal - price) + rng.gauss(0, 0.01) * price))
    for s in ctx.suppliers:
        s.sold_today = 0
    # People out of work slowly accept less, never below a floor tied to the price level.
    ctx.session.execute(
        update(Employee)
        .where(Employee.world_id == w.id, Employee.status == "unemployed")
        .values(salary_expectation=func.greatest(func.round(Employee.salary_expectation * Decimal("0.995"), 2), money(42 * w.price_level)))
    )
    if pace > 1:
        ctx.session.execute(
            update(Employee).where(Employee.world_id == w.id).values(
                salary_expectation=func.round(Employee.salary_expectation * money(pace * 10000) / 10000, 2)
            )
        )


def calculate_demand(ctx: Context) -> None:
    """Step 4. Each household decides how much it is willing to spend today, from what it earns and owns."""
    confidence = ctx.world.confidence * ctx.effect("spending")
    by_region = {r.id: ctx.effect("region_demand", r.key) for r in ctx.regions.values()}
    for c in ctx.session.scalars(select(Customer).where(Customer.world_id == ctx.world.id).order_by(Customer.id)):
        cash = float(ctx.ledger.cash(c.entity_id))
        budget = (0.5 * min(c.income, cash) + 0.05 * cash) * confidence * by_region[c.region_id]
        c.budget_today = money(min(budget, cash))


def open_market_row(ctx: Context, market: Market) -> None:
    """Today's figures for one market, filled in while people shop and completed at the close."""
    ctx.session.add(
        MarketPrice(
            world_id=ctx.world.id, market_id=market.id, day=ctx.day,
            average_price=money(float(market.reference_price) * ctx.world.price_level), units_sold=0, company_revenue=0,
            incumbent_revenue=0, products_offered=0, demand_index=market.demand_index, concentration=0.0,
        )
    )


def update_markets(ctx: Context) -> None:
    """Step 5. Demand drifts around its long-run level; expired arrangements lapse; today's market rows open."""
    rng = ctx.rng("markets")
    for m in ctx.markets.values():
        season = 1 + 0.06 * math.sin(2 * math.pi * (ctx.day / 28 + m.labour_hours))
        goal = season * ctx.effect("market_demand", m.key)
        m.demand_index = round(min(2.5, max(0.4, m.demand_index + 0.35 * (goal - m.demand_index) + rng.gauss(0, 0.02))), 4)
        open_market_row(ctx, m)
    for c in ctx.live_companies:
        c.awareness = round(c.awareness * 0.97, 3)
        c.reputation = round(c.reputation + 0.01 * (50 - c.reputation), 3)
    for proposal in ctx.session.scalars(
        select(Proposal).where(Proposal.world_id == ctx.world.id, Proposal.status == "pending", Proposal.day < ctx.day - 3)
    ):
        proposal.status, proposal.resolved_day = "expired", ctx.day
