"""Steps 8 to 10: turn agent decisions into validated, ordered, executed actions.

Handlers are the only way an agent can affect the world. Each one checks that the company may do what it asks and can
pay for it, then posts through the ledger. A refused action changes nothing."""

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from ..agents import schemas as a
from ..agents.realnames import names_one
from ..ledger.service import InsufficientFunds
from ..models import (
    AgentDecision,
    Company,
    CompanyRegion,
    DecisionAction,
    Event,
    Loan,
    Market,
    Product,
    Property,
    Region,
    SupplierContract,
    Visit,
)
from ..money import ZERO, money
from . import credit, deals, economy, labour, visits
from .context import Context
from .production import TIERS, buy_materials, write_off_stock
from .refusal import Refused, short_of_cash

log = logging.getLogger(__name__)

OUTLET_FEE = Decimal("500.00")
NEW_MARKET_FEE = Decimal("2000.00")
MAX_PRODUCTS = 6
CONTRACT_PAUSE = 30  # days before a supplier trusts a broken promise again
MAX_MARKETS = 18


@dataclass(slots=True)
class Order:
    company: Company
    row: DecisionAction
    action: Any
    rank: tuple


# Lower runs first. Money comes in before it is spent; responses settle before new offers go out.
PRIORITY = {
    "establish_company": 0, "set_strategy": 1, "respond_proposal": 2, "take_loan": 3, "discontinue_product": 4,
    "dismiss": 5, "end_lease": 6, "adjust_salaries": 7, "negotiate_supplier": 8, "lease_property": 9,
    "expand_region": 10, "open_market": 11, "hire": 12, "create_product": 13, "set_price": 14, "set_production": 15,
    "buy_materials": 16, "invest_research": 17, "launch_marketing": 18, "repay_loan": 19, "propose_partnership": 20,
    "propose_investment": 21, "propose_acquisition": 22, "visit_business": 23, "pay_dividend": 24,
}


def carry_out_decisions(ctx: Context) -> None:
    """Most orders take effect now. Talks with a supplier or another CEO wait for the meeting later today."""
    orders = resolve_order(ctx, validate_decisions(ctx))
    now = [o for o in orders if o.action.type not in visits.TALKS]
    for order in now:
        _run(ctx, order)
    for order in visits.plan_day(ctx, now, [o for o in orders if o.action.type in visits.TALKS]):
        _run(ctx, order)


def hold_meetings(ctx: Context) -> None:
    """Start and end this hour's visits. What was agreed takes effect as the visit ends."""
    visits.carry_on(ctx, lambda visit: _settle(ctx, visit))


def _settle(ctx: Context, visit: Visit) -> DecisionAction | None:
    row = ctx.session.get(DecisionAction, visit.decision_action_id) if visit.decision_action_id else None
    if row is None or row.status != "pending":
        return row
    action, problem = a.parse_action(row.parameters)
    if action is None:
        row.status, row.detail = "rejected", problem
    else:
        _run(ctx, Order(ctx.companies[visit.company_id], row, action, ()))
    return row


def _run(ctx: Context, order: Order) -> None:
    if order.company.status not in ("active", "distressed"):
        order.row.status, order.row.detail = "failed", "the company no longer operates independently"
        return
    _execute(ctx, order)


def _execute(ctx: Context, order: Order) -> None:
    """Each action runs in its own savepoint: it happens completely or not at all, and cannot take the tick down with it."""
    ctx.session.flush()
    name = order.company.name  # after a failed flush the company cannot be read until the rollback
    mark, savepoint = ctx.ledger.mark(), ctx.session.begin_nested()
    try:
        detail = HANDLERS[order.action.type](ctx, order.company, order.action)
        savepoint.commit()
        order.row.status, order.row.detail = "executed", detail
        return
    except Refused as refusal:
        status, reason = refusal.status, str(refusal)
    except InsufficientFunds:
        status, reason = "failed", "not enough cash"
    except Exception:
        log.exception("action %s of %s failed unexpectedly", order.action.type, name)
        status, reason = "failed", "the action could not be completed"
    savepoint.rollback()
    ctx.ledger.rollback(mark)
    ctx.forget()
    order.row.status, order.row.detail = status, reason


def validate_decisions(ctx: Context) -> list[Order]:
    """Step 8. Re-parse every stored action; whatever does not fit the contract is rejected here."""
    by_agent = {agent.id: company_id for company_id, agent in ctx.agents.items()}
    decisions = ctx.session.scalars(
        select(AgentDecision)
        .where(AgentDecision.world_id == ctx.world.id, AgentDecision.day == ctx.day, AgentDecision.status == "pending")
        .order_by(AgentDecision.agent_id)
    ).all()
    orders = []
    for decision in decisions:
        decision.status = "executed"
        company = ctx.companies.get(decision.company_id)
        rows = ctx.session.scalars(
            select(DecisionAction).where(DecisionAction.decision_id == decision.id).order_by(DecisionAction.position)
        ).all()
        if company is None or by_agent.get(decision.agent_id) != company.id:
            decision.status, decision.error = "failed", "the agent does not run this company"
            continue
        for row in rows[: a.MAX_ACTIONS]:
            action, problem = a.parse_action(row.parameters)
            if action is None:
                row.status, row.detail = "rejected", problem
                continue
            orders.append(Order(company, row, action, ()))
        for row in rows[a.MAX_ACTIONS :]:
            row.status, row.detail = "rejected", f"more than {a.MAX_ACTIONS} actions in one day"
    return orders


def resolve_order(ctx: Context, orders: list[Order]) -> list[Order]:
    """Step 9. Scarce people go to the best-paying employer; everything else rotates daily so nobody is always first."""
    turn = {c: i for i, c in enumerate(sorted(ctx.companies))}
    count = max(1, len(turn))
    for order in orders:
        bid = -order.action.daily_salary if order.action.type == "hire" else ZERO
        order.rank = (
            PRIORITY[order.action.type], bid, (turn[order.company.id] + ctx.day) % count, order.row.position,
        )
    return sorted(orders, key=lambda o: o.rank)


# Lookups that also check ownership


def _established(company: Company) -> None:
    if not company.established:
        raise Refused("the company has not been established yet")


def _product(ctx: Context, company: Company, product_id: int) -> Product:
    product = ctx.products.get(product_id)
    if product is None or product.company_id != company.id or product.status != "active":
        raise Refused(f"product {product_id} is not one of your active products")
    return product


def _market(ctx: Context, key: str) -> Market:
    if key not in ctx.market_by_key:
        raise Refused(f"there is no market called {key}")
    return ctx.market_by_key[key]


def _region(ctx: Context, key: str) -> Region:
    if key not in ctx.region_by_key:
        raise Refused(f"there is no region called {key}")
    return ctx.region_by_key[key]


def _spend(ctx: Context, company: Company, amount: Decimal, account: str, kind: str, description: str) -> None:
    if ctx.cash(company) < amount:
        raise short_of_cash(amount, ctx.cash(company))
    ctx.pay(company.entity_id, ctx.general, amount, account, "revenue", kind, description)


def _check_price(ctx: Context, market: Market, price: Decimal) -> None:
    reference = float(market.reference_price) * ctx.world.price_level
    if not reference * 0.15 <= float(price) <= reference * 6:
        raise Refused(f"a price of {price} is implausible in this market (reference €{reference:,.2f})")


def _own_words(ctx: Context, name: str, *prose: str) -> None:
    """Companies trade under their own name and say nothing about real companies."""
    for real in sorted(ctx.real_names):
        if names_one(name, [real], strict=True) or any(names_one(text, [real]) for text in prose):
            raise Refused(f"{real} is the name of an existing company; use your own words")


# Handlers


def establish_company(ctx: Context, company: Company, act: a.EstablishCompany) -> str:
    if company.established:
        raise Refused("the company is already established")
    region, market = _region(ctx, act.home_region), _market(ctx, act.focus_market)
    if any(c.name.casefold() == act.name.casefold() for c in ctx.companies.values() if c.id != company.id):
        raise Refused("that company name is taken")
    _own_words(ctx, act.name, act.mission)
    company.home_region_id = region.id
    try:
        _lease(ctx, company, region, "studio")
    except Refused:
        company.home_region_id = None
        raise
    company.name, company.mission, company.established = act.name, act.mission, True
    company.focus_market_id, company.founded_day = market.id, ctx.day
    _open_region(ctx, company, region)
    ceo = ctx.ceos[company.ceo_id]
    ctx.event("company_founded", "company", f"{ceo.name} founds {company.name} in {region.city}",
              f"The company sets out to compete in {market.name.lower()}. {act.mission}", major=True, company=company,
              region_id=region.id, market_id=market.id)
    return f"founded in {region.city}"


def set_strategy(ctx: Context, company: Company, act: a.SetStrategy) -> str:
    market = _market(ctx, act.focus_market) if act.focus_market else None
    if act.strategy:
        company.strategy = act.strategy
    if act.goals:
        company.goals = list(act.goals)
    if market:
        company.focus_market_id = market.id
    ctx.event("strategy", "company", f"{company.name} adjusts its strategy", act.strategy, company=company,
              market_id=market.id if market else None)
    return "strategy recorded"


def create_product(ctx: Context, company: Company, act: a.CreateProduct) -> str:
    _established(company)
    market = _market(ctx, act.market)
    own = ctx.products_of(company.id)
    if len(own) >= MAX_PRODUCTS:
        raise Refused(f"a company can run at most {MAX_PRODUCTS} products")
    if any(p.name.casefold() == act.name.casefold() for p in own):
        raise Refused("you already sell a product with that name")
    _own_words(ctx, act.name, act.description)
    _check_price(ctx, market, act.target_price)
    cost, quality, _, _ = TIERS[act.tier]
    _spend(ctx, company, cost, "research", "product_launch", f"Development of {act.name}")
    researchers = sum(e.productivity for e in ctx.staff[company.id] if e.role == "research")
    luck = ctx.rng("launch", ctx.ceos[company.ceo_id].name, act.name).gauss(0, 4)
    product = Product(
        world_id=ctx.world.id, company_id=company.id, market_id=market.id, name=act.name, description=act.description,
        tier=act.tier, price=act.target_price, production_target=act.units_per_day, launched_day=ctx.day,
        quality=round(min(95.0, max(10.0, quality + min(10, 1.5 * researchers) + company.innovation * 0.08 + luck)), 2),
        rating=0.0, rating_count=0, units_sold=0, sold_today=0, produced_today=0, unmet_demand=0, status="active",
    )
    first = not any(p.market_id == market.id for p in ctx.products.values())
    ctx.session.add(product)
    ctx.session.flush()
    ctx.products[product.id] = product
    ctx.event("product_launch", "company", f"{company.name} launches {product.name}",
              f"A {act.tier} {market.name.lower()} product at €{product.price}. {act.description}", major=first,
              company=company, market_id=market.id, product_id=product.id, price=str(product.price))
    return f"launched with quality {product.quality:.0f}"


def set_price(ctx: Context, company: Company, act: a.SetPrice) -> str:
    product = _product(ctx, company, act.product_id)
    _check_price(ctx, ctx.markets[product.market_id], act.price)
    old = product.price
    if act.price == old:
        return "price unchanged"
    product.price = act.price
    change = float(act.price / old - 1)
    if abs(change) >= 0.05:
        ctx.event("price_change", "market", f"{company.name} {'raises' if change > 0 else 'cuts'} {product.name} to €{act.price}",
                  f"The price moves {change:+.0%} from €{old}.", company=company, market_id=product.market_id,
                  product_id=product.id, old=str(old), new=str(act.price))
    return f"price {old} to {act.price}"


def set_production(ctx: Context, company: Company, act: a.SetProduction) -> str:
    product = _product(ctx, company, act.product_id)
    old, product.production_target = product.production_target, act.units_per_day
    return f"daily target {old} to {act.units_per_day}"


def discontinue_product(ctx: Context, company: Company, act: a.DiscontinueProduct) -> str:
    product = _product(ctx, company, act.product_id)
    recovered = clear_stock(ctx, company, ctx.stock(company.id, product_id=product.id), Decimal("0.5"), f"Clearance of {product.name}")
    product.status, product.production_target = "discontinued", 0
    ctx.event("product_discontinued", "company", f"{company.name} drops {product.name}",
              f"The product sold {product.units_sold:,} units since day {product.launched_day}.", company=company,
              market_id=product.market_id, product_id=product.id)
    return f"discontinued, clearance raised {recovered}"


def clear_stock(ctx: Context, company: Company, stock, fraction: Decimal, description: str) -> Decimal:
    """Sell stock to incumbent traders at a fraction of cost; the rest is a loss."""
    if not stock.quantity:
        return ZERO
    proceeds = min(money(stock.total_cost * fraction), ctx.ledger.cash(ctx.general))
    if proceeds > 0:
        ctx.pay(ctx.general, company.entity_id, proceeds, "operations", "income", "clearance", description)
    write_off_stock(ctx, company, stock, description)
    return proceeds


def invest_research(ctx: Context, company: Company, act: a.InvestResearch) -> str:
    product = _product(ctx, company, act.product_id)
    _spend(ctx, company, act.amount, "research", "research", f"Research on {product.name}")
    team = sum(e.productivity for e in ctx.staff[company.id] if e.role == "research")
    scale = max(1.0, float(ctx.markets[product.market_id].reference_price) / 150) ** 0.5
    luck = ctx.rng("research", ctx.ceos[company.ceo_id].name, product.name).uniform(0.6, 1.4)
    # Returns diminish over the whole day's budget, so splitting it into many small actions brings nothing.
    before = ctx.research_today[product.id]
    ctx.research_today[product.id] += float(act.amount)
    effort = math.sqrt(before + float(act.amount)) - math.sqrt(before)
    gain = 7.0 * effort / math.sqrt(1000) / scale * (1 - product.quality / 100) * (1 + 0.15 * min(team, 6)) * luck
    gain = min(gain, 12.0)
    product.quality = round(min(98.0, product.quality + gain), 2)
    company.innovation = round(min(100.0, company.innovation + effort / 25), 2)
    if gain >= 5:
        ctx.event("breakthrough", "company", f"{company.name} makes a leap with {product.name}",
                  f"Research lifts quality by {gain:.1f} points to {product.quality:.0f}.", company=company,
                  market_id=product.market_id, product_id=product.id)
    return f"quality +{gain:.1f}"


def launch_marketing(ctx: Context, company: Company, act: a.LaunchMarketing) -> str:
    _established(company)
    _own_words(ctx, "", act.message)
    _spend(ctx, company, act.amount, "marketing", "marketing", f"Campaign by {company.name}")
    reach = 1 - math.exp(-float(act.amount) / 1800)
    partners = [p for p in ctx.partnerships if p.kind == "co_marketing" and company.id in (p.company_a_id, p.company_b_id)]
    gain = (100 - company.awareness) * reach * (1.15 if partners else 1.0)
    company.awareness = round(min(100.0, company.awareness + gain), 3)
    for p in partners:  # allies share a third of the attention
        ally = ctx.companies[p.company_b_id if p.company_a_id == company.id else p.company_a_id]
        ally.awareness = round(min(100.0, ally.awareness + (100 - ally.awareness) * reach / 3), 3)
    if act.amount >= 1000:
        ctx.event("campaign", "company", f"{company.name} runs a €{act.amount:,.0f} campaign", act.message, company=company)
    return f"awareness +{gain:.1f}"


def hire(ctx: Context, company: Company, act: a.Hire) -> str:
    _established(company)
    room = ctx.headcount_capacity(company.id) - len(ctx.staff[company.id])
    if room <= 0:
        raise Refused("the premises are full: lease more space first", failed=True)
    hired = []
    for person in labour.candidates(ctx, company, act.daily_salary)[: min(room, act.count)]:
        if ctx.cash(company) < labour.HIRING_FEE + act.daily_salary:
            break
        _spend(ctx, company, labour.HIRING_FEE, "operations", "hiring_fee", "Recruitment agency fee")
        labour.employ(ctx, company, person, act.role, act.daily_salary)
        hired.append(person)
    if not hired:
        raise Refused("nobody suitable accepted the salary, or there is no cash to hire", failed=True)
    ctx.event("hiring", "labour", f"{company.name} hires {len(hired)} in {act.role}",
              f"The offer is €{act.daily_salary} a day.", company=company, count=len(hired), role=act.role)
    return f"hired {len(hired)} of {act.count}"


def dismiss(ctx: Context, company: Company, act: a.Dismiss) -> str:
    team = sorted((e for e in ctx.staff[company.id] if e.role == act.role), key=lambda e: (e.productivity / float(e.salary or 1), e.id))
    if not team:
        raise Refused(f"nobody works in {act.role}")
    released = 0
    for person in team[: act.count]:
        if not labour.settle_unpaid_wages(ctx, company, person):
            continue
        # Two days of severance when it can be paid.
        severance = min(person.salary * 2, ctx.cash(company))
        labour.pay_wages(ctx, company.entity_id, [(person, severance)])
        labour.release(ctx, person)
        released += 1
    if not released:
        raise Refused("unpaid wages must be settled before anyone can be dismissed", failed=True)
    company.reputation = round(max(0.0, company.reputation - 0.3 * released), 3)
    ctx.event("layoffs", "labour", f"{company.name} lets {released} go", f"The cuts fall in {act.role}.",
              major=released >= 8, company=company, count=released, role=act.role)
    return f"dismissed {released}"


def adjust_salaries(ctx: Context, company: Company, act: a.AdjustSalaries) -> str:
    team = ctx.staff[company.id]
    if not team:
        raise Refused("there are no employees")
    if act.percent < 0 and any(person.unpaid_wages > 0 for person in team):
        raise Refused("pay the wages you owe before cutting salaries")
    factor = 1 + Decimal(str(act.percent)) / 100
    left = 0
    for person in list(team):
        salary = money(person.salary * factor)
        if salary < person.salary_expectation * Decimal("0.95") and act.percent < 0:
            labour.release(ctx, person)
            left += 1
        else:
            person.salary = salary
    return f"salaries {act.percent:+.1f}%" + (f", {left} people quit" if left else "")


def buy_materials_action(ctx: Context, company: Company, act: a.BuyMaterials) -> str:
    _established(company)
    resource = ctx.resource_by_key.get(act.resource)
    if resource is None:
        raise Refused(f"there is no resource called {act.resource}")
    bought = buy_materials(ctx, company, resource, act.quantity, ctx.cash(company), act.max_unit_price)
    if not bought:
        raise Refused("no supplier could deliver at that price, or there is no cash", failed=True)
    return f"bought {bought} of {act.quantity}"


def negotiate_supplier(ctx: Context, company: Company, act: a.NegotiateSupplier) -> str:
    _established(company)
    supplier = next((s for s in ctx.suppliers if s.id == act.supplier_id), None)
    if supplier is None:
        raise Refused(f"there is no supplier {act.supplier_id}")
    if any(c.company_id == company.id and c.supplier_id == supplier.id for c in ctx.contracts):
        raise Refused("you already have a contract with this supplier")
    broken = ctx.session.scalars(
        select(Event).where(Event.company_id == company.id, Event.kind == "contract_ended", Event.day > ctx.day - CONTRACT_PAUSE)
    )
    if any(e.data.get("supplier_id") == supplier.id for e in broken):
        raise Refused("the supplier remembers the volume you promised and did not buy", failed=True)
    volume = min(1.0, act.daily_volume / supplier.daily_capacity * 4)
    commitment = min(1.0, act.term_days / 60)
    standing = (company.reputation - 50) / 100
    ceiling = supplier.flexibility * (6 + 12 * volume + 5 * commitment + 4 * standing)
    ceiling += ctx.rng("negotiation", ctx.ceos[company.ceo_id].name, supplier.name).uniform(-1.5, 1.5)
    if act.discount_pct > ceiling:
        raise Refused(f"the supplier declined {act.discount_pct:.0f}%", failed=True)
    contract = SupplierContract(
        world_id=ctx.world.id, company_id=company.id, supplier_id=supplier.id, discount_pct=round(act.discount_pct, 2),
        daily_volume=act.daily_volume, start_day=ctx.day, end_day=ctx.day + act.term_days,
    )
    ctx.session.add(contract)
    ctx.contracts.append(contract)
    ctx.event("supply_contract", "deal", f"{company.name} signs a supply contract for {ctx.resources[supplier.resource_id].name.lower()}",
              f"A {act.term_days}-day contract at {act.discount_pct:.0f}% below list price.", company=company)
    return f"contract signed at {act.discount_pct:.0f}% discount"


def take_loan(ctx: Context, company: Company, act: a.TakeLoan) -> str:
    _established(company)
    limit = credit.credit_limit(ctx, company)
    amount = min(act.amount, limit)
    if amount < 100:
        raise Refused(f"the bank declined: available credit is €{limit:,.2f}", failed=True)
    loan = credit.lend(ctx, company, amount, act.term_days)
    ctx.event("loan", "finance", f"{company.name} borrows €{amount:,.0f}",
              f"The Bank of Novara lends for {act.term_days} days at {loan.daily_rate:.3%} a day.", major=amount >= 20_000,
              company=company, amount=str(amount))
    return f"borrowed €{amount:,.2f} at {loan.daily_rate:.3%} a day"


def repay_loan(ctx: Context, company: Company, act: a.RepayLoan) -> str:
    loan = ctx.session.get(Loan, act.loan_id)
    if loan is None or loan.company_id != company.id or loan.status != "active":
        raise Refused(f"loan {act.loan_id} is not one of your active loans")
    paid = credit.repay(ctx, company, loan, act.amount)
    if not paid:
        raise Refused("no cash to repay with", failed=True)
    return f"repaid €{paid:,.2f}"


def _lease(ctx: Context, company: Company, region: Region, kind: str) -> Property:
    vacant = ctx.session.scalars(
        select(Property)
        .where(Property.world_id == ctx.world.id, Property.region_id == region.id, Property.kind == kind,
               Property.tenant_company_id.is_(None))
        .order_by(Property.daily_rent, Property.id)
    ).first()
    if vacant is None:
        raise Refused(f"no vacant {kind} in {region.name}", failed=True)
    deposit = vacant.daily_rent * 3
    _spend(ctx, company, deposit, "rent", "lease_fee", f"Letting fee for {vacant.name}")
    held = ctx.leases[company.id]  # before the change: a first look afterwards would list the place twice
    vacant.tenant_company_id, vacant.leased_day = company.id, ctx.day
    held.append(vacant)
    ctx.session.flush()
    return vacant


def _open_region(ctx: Context, company: Company, region: Region) -> None:
    ctx.session.add(CompanyRegion(company_id=company.id, region_id=region.id, opened_day=ctx.day))
    ctx.company_regions[company.id].add(region.id)


def lease_property(ctx: Context, company: Company, act: a.LeaseProperty) -> str:
    _established(company)
    place = _lease(ctx, company, ctx.regions[company.home_region_id], act.kind)  # type: ignore[index]
    ctx.event("lease", "company", f"{company.name} moves into {place.name}",
              f"A {act.kind} for up to {place.capacity} people at €{place.daily_rent} a day.", company=company,
              major=act.kind == "factory", region_id=place.region_id)
    return f"leased {place.name}"


def end_lease(ctx: Context, company: Company, act: a.EndLease) -> str:
    place = next((p for p in ctx.leases[company.id] if p.id == act.property_id), None)
    if place is None:
        raise Refused(f"property {act.property_id} is not leased by you")
    if ctx.headcount_capacity(company.id) - place.capacity < len(ctx.staff[company.id]):
        raise Refused("the remaining premises cannot hold your staff")
    others = [p for p in ctx.leases[company.id] if p.id != place.id and p.region_id == place.region_id and p.kind == "outlet"]
    if place.kind == "outlet" and not others and place.region_id != company.home_region_id:
        ctx.session.execute(
            CompanyRegion.__table__.delete().where(  # type: ignore[attr-defined]
                CompanyRegion.company_id == company.id, CompanyRegion.region_id == place.region_id
            )
        )
        ctx.company_regions[company.id].discard(place.region_id)
    elif place.kind != "outlet" and len([p for p in ctx.leases[company.id] if p.kind != "outlet"]) == 1:
        raise Refused("a company needs at least one workplace")
    ctx.vacate(place)
    ctx.leases[company.id].remove(place)
    return f"left {place.name}"


def expand_region(ctx: Context, company: Company, act: a.ExpandRegion) -> str:
    _established(company)
    region = _region(ctx, act.region)
    if region.id in ctx.company_regions[company.id]:
        raise Refused(f"you already sell in {region.name}")
    if ctx.cash(company) < OUTLET_FEE * 2:
        raise short_of_cash(OUTLET_FEE * 2, ctx.cash(company))
    _lease(ctx, company, region, "outlet")
    _spend(ctx, company, OUTLET_FEE, "operations", "expansion", f"Opening in {region.name}")
    _open_region(ctx, company, region)
    ctx.event("expansion", "company", f"{company.name} opens in {region.city}",
              f"The company now sells in {len(ctx.company_regions[company.id])} of {len(ctx.regions)} regions.",
              major=len(ctx.company_regions[company.id]) == len(ctx.regions), company=company, region_id=region.id)
    return f"opened in {region.city}"


def open_market(ctx: Context, company: Company, act: a.OpenMarket) -> str:
    _established(company)
    parent = _market(ctx, act.parent_market)
    key = "".join(ch if ch.isascii() and ch.isalnum() else "_" for ch in act.name.lower()).strip("_")[:36]
    if len(key) < 3 or not key[0].isalpha():
        raise Refused("the market needs a plain name")
    if key in ctx.market_by_key or any(m.name.casefold() == act.name.casefold() for m in ctx.markets.values()):
        raise Refused("that market already exists")
    _own_words(ctx, act.name, act.description)
    if len(ctx.markets) >= MAX_MARKETS:
        raise Refused("consumers have no appetite for another new category")
    _spend(ctx, company, NEW_MARKET_FEE, "research", "market_creation", f"Creating the {act.name} market")
    rng = ctx.rng("new-market", key)
    luck = rng.uniform(0.35, 1.5) * (1 + company.innovation / 200)
    market = Market(
        world_id=ctx.world.id, key=key, name=act.name, description=act.description, parent_key=parent.key,
        budget_weight=round(min(0.06, parent.budget_weight * 0.35) * luck, 5),
        reference_price=money(float(parent.reference_price) * rng.uniform(1.0, 1.4)), recipe=dict(parent.recipe),
        labour_hours=round(parent.labour_hours * rng.uniform(0.9, 1.15), 3), elasticity=round(parent.elasticity * 0.8, 3),
        quality_weight=round(parent.quality_weight * 1.15, 3), perishable=parent.perishable, demand_index=1.0,
        opened_day=ctx.day, opened_by_company_id=company.id,
    )
    ctx.session.add(market)
    ctx.session.flush()
    ctx.markets[market.id] = market
    ctx.market_by_key[key] = market
    economy.open_market_row(ctx, market)
    company.innovation = round(min(100.0, company.innovation + 10), 2)
    ctx.event("market_created", "market", f"{company.name} creates a new market: {act.name}", act.description, major=True,
              company=company, market_id=market.id)
    return f"market {key} opened"


def visit_business(ctx: Context, company: Company, act: a.VisitBusiness) -> str:
    _established(company)
    other = deals.other_company(ctx, company, act.company_id)
    return visits.observe(ctx, other) if act.purpose == "observe" else visits.network(ctx, company, other)


def pay_dividend(ctx: Context, company: Company, act: a.PayDividend) -> str:
    if ctx.cash(company) < act.amount:
        raise short_of_cash(act.amount, ctx.cash(company))
    if ctx.ledger.tangible_equity(company.entity_id) - act.amount < ctx.ledger.owed(company.entity_id, "capital"):
        raise Refused("dividends may only be paid from profit, never from the capital that shareholders paid in")
    if company.days_in_arrears:
        raise Refused("obligations come before dividends")
    deals.distribute_to_shareholders(ctx, company, act.amount, "dividend")
    ctx.event("dividend", "finance", f"{company.name} pays a €{act.amount:,.0f} dividend", "", company=company, amount=str(act.amount))
    return f"paid €{act.amount:,.2f}"


Handler = Callable[[Context, Company, Any], str]
HANDLERS: dict[str, Handler] = {
    "establish_company": establish_company, "set_strategy": set_strategy, "create_product": create_product,
    "set_price": set_price, "set_production": set_production, "discontinue_product": discontinue_product,
    "invest_research": invest_research, "launch_marketing": launch_marketing, "hire": hire, "dismiss": dismiss,
    "adjust_salaries": adjust_salaries, "buy_materials": buy_materials_action, "negotiate_supplier": negotiate_supplier,
    "take_loan": take_loan, "repay_loan": repay_loan, "lease_property": lease_property, "end_lease": end_lease,
    "expand_region": expand_region, "open_market": open_market, "pay_dividend": pay_dividend,
    "propose_partnership": deals.propose_partnership, "propose_investment": deals.propose_investment,
    "propose_acquisition": deals.propose_acquisition, "respond_proposal": deals.respond_proposal, "visit_business": visit_business,
}
