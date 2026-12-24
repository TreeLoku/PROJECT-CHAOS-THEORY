"""Steps 14 to 16 and 19: statements, valuations, reputation and the daily snapshot. All derived from ledger and sales."""

import hashlib
import json
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import case, func, select, text

from ..models import (
    Brand,
    BrandDay,
    Company,
    CompanyFinance,
    EconomySnapshot,
    Employee,
    Investment,
    MarketPrice,
    Shareholder,
    Transaction,
)
from ..money import ZERO, money
from .context import Context

EXPENSE_COLUMNS = {
    "cost_of_goods": "cost_of_goods", "wages": "wages", "rent": "rent", "marketing": "marketing", "research": "research",
    "interest": "interest", "taxes": "taxes", "operations": "other_expenses", "losses": "other_expenses",
    "transfers": "other_expenses",
}


def close_markets(ctx: Context) -> None:
    """Fill in today's market rows from recorded sales."""
    sales = ctx.session.execute(
        select(Transaction.market_id, Transaction.payee_entity_id, func.sum(Transaction.amount), func.sum(Transaction.quantity))
        .where(Transaction.world_id == ctx.world.id, Transaction.day == ctx.day, Transaction.kind == "sale")
        .group_by(Transaction.market_id, Transaction.payee_entity_id)
    ).all()
    by_market: dict[int, list[tuple[int, Decimal, int]]] = defaultdict(list)
    for market_id, entity, amount, units in sales:
        assert market_id is not None and units is not None  # sales always carry both
        by_market[market_id].append((entity, amount, int(units)))
    branded: dict[int, tuple[int, Decimal]] = {
        market_id: (int(units), revenue) for market_id, units, revenue in ctx.session.execute(
            select(Brand.market_id, func.sum(BrandDay.units_sold), func.sum(BrandDay.revenue))
            .join(BrandDay, BrandDay.brand_id == Brand.id)
            .where(Brand.world_id == ctx.world.id, BrandDay.day == ctx.day).group_by(Brand.market_id)
        )
    }
    rows = ctx.session.scalars(select(MarketPrice).where(MarketPrice.world_id == ctx.world.id, MarketPrice.day == ctx.day))
    for row in rows:
        market, sold = ctx.markets[row.market_id], by_market[row.market_id]
        row.company_revenue = sum((a for _, a, _ in sold), ZERO)
        row.units_sold = sum(u for _, _, u in sold)
        incumbent_price = ctx.brand_price(market, None)
        brand_units, brand_revenue = branded.get(market.id, (0, ZERO))
        traded = row.units_sold + brand_units + (row.incumbent_revenue - brand_revenue) / incumbent_price
        row.average_price = money((row.company_revenue + row.incumbent_revenue) / traded) if traded else incumbent_price
        row.products_offered = sum(1 for p in ctx.products.values() if p.market_id == market.id and p.status == "active")
        if row.company_revenue:
            row.concentration = round(sum(float(a / row.company_revenue) ** 2 for _, a, _ in sold), 4)


def close_finances(ctx: Context) -> dict[int, CompanyFinance]:
    """Steps 14 and 15: one statement per company, from today's journal lines and closing balances."""
    entities = {c.entity_id: c for c in ctx.companies.values()}
    movements: dict[int, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    for entity, code, net in ctx.session.execute(
        text(
            "select l.entity_id, a.code, sum(l.debit - l.credit) from journal_lines l join ledger_accounts a on a.id = l.account_id "
            "where l.day = :day and l.entity_id = any(:entities) and a.type in ('income','expense') group by 1, 2"
        ),
        {"day": ctx.day, "entities": list(entities)},
    ):
        movements[entity][code] = net
    units = {
        entity: int(n or 0) for entity, n in ctx.session.execute(
            select(Transaction.payee_entity_id, func.sum(Transaction.quantity))
            .where(Transaction.world_id == ctx.world.id, Transaction.day == ctx.day, Transaction.kind == "sale")
            .group_by(Transaction.payee_entity_id)
        )
    }
    shares = _market_shares(ctx)
    result = {}
    for company in ctx.companies.values():
        if company.closed_day is not None and company.closed_day < ctx.day:
            continue
        today, held = movements[company.entity_id], ctx.ledger.balances(company.entity_id)
        columns: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for code, column in EXPENSE_COLUMNS.items():
            columns[column] += today[code]
        revenue = -today["revenue"]
        other_income = -(today["income"] + today["interest_income"] + today["tax_income"])
        net = revenue + other_income - sum(columns.values(), ZERO)
        assets = held["cash"] + held["inventory"] + held["investments"] + held["goodwill"]
        payables = -(held["wages_payable"] + held["tax_payable"] + held["tax_overdue"] + held["accounts_payable"])
        debts = -held["loans_payable"]
        row = CompanyFinance(
            world_id=ctx.world.id, company_id=company.id, day=ctx.day, revenue=revenue, other_income=other_income,
            net_profit=net, cash=held["cash"], inventory_value=held["inventory"], investments_value=held["investments"],
            other_assets=held["goodwill"], total_assets=assets, loans=debts, payables=payables,
            total_liabilities=debts + payables, equity=assets - debts - payables, valuation=ZERO,
            units_sold=units.get(company.entity_id, 0), market_share=round(shares.get(company.entity_id, 0.0), 5),
            headcount=len(ctx.staff[company.id]), reputation=company.reputation, satisfaction=company.satisfaction, **columns,
        )
        ctx.session.add(row)
        result[company.id] = row
    ctx.session.flush()
    for company_id, row in result.items():
        company = ctx.companies[company_id]
        if company.status in ("active", "distressed"):
            company.valuation = value_company(ctx, company, row)
        row.valuation = company.valuation
    return result


def _market_shares(ctx: Context) -> dict[int, float]:
    """A company's sales as a share of all spending, incumbents included, in the markets where it sold something today."""
    totals = {
        r.market_id: r.company_revenue + r.incumbent_revenue
        for r in ctx.session.scalars(select(MarketPrice).where(MarketPrice.world_id == ctx.world.id, MarketPrice.day == ctx.day))
    }
    own: dict[int, Decimal] = defaultdict(lambda: ZERO)
    arena: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for entity, market_id, amount in ctx.session.execute(
        select(Transaction.payee_entity_id, Transaction.market_id, func.sum(Transaction.amount))
        .where(Transaction.world_id == ctx.world.id, Transaction.day == ctx.day, Transaction.kind == "sale")
        .group_by(Transaction.payee_entity_id, Transaction.market_id)
    ):
        assert market_id is not None
        own[entity] += amount
        arena[entity] += totals.get(market_id, ZERO)
    return {e: float(a / arena[e]) for e, a in own.items() if arena[e]}


def net_assets(ctx: Context, company: Company) -> Decimal:
    """Equity, with stakes in other companies counted at their share of what those companies really own.

    At purchase price, companies that keep investing in each other would all grow rich from the same money."""
    ledger = ctx.ledger
    stakes = ZERO
    for held in ctx.session.scalars(
        select(Shareholder).where(Shareholder.holder_entity_id == company.entity_id, Shareholder.shares > 0).order_by(Shareholder.id)
    ):
        target = ctx.companies[held.company_id]
        stakes += max(ZERO, ledger.tangible_equity(target.entity_id)) * held.shares / target.shares_outstanding
    return money(ledger.equity(company.entity_id) - ledger.balance(company.entity_id, "investments") + stakes)


def value_company(ctx: Context, company: Company, today: CompanyFinance) -> Decimal:
    """Net assets, plus thirty days of recent average operating profit (one-off gains excluded), plus a brand premium on recent sales."""
    profit, revenue = ctx.session.execute(
        select(func.sum(CompanyFinance.net_profit - CompanyFinance.other_income), func.sum(CompanyFinance.revenue)).where(
            CompanyFinance.company_id == company.id, CompanyFinance.day > ctx.day - 14
        )
    ).one()
    # Always over fourteen days: a young company is not judged as if its founding costs came back every day.
    profit, revenue = Decimal(profit or 0) / 14, Decimal(revenue or 0) / 14
    brand = revenue * Decimal(str(max(0.0, company.reputation - 40) / 100)) * 8
    fair = max(ZERO, net_assets(ctx, company) + profit * (30 if profit > 0 else 12) + brand)
    return money(fair if today.day <= 1 else (company.valuation + fair) / 2)


def update_standing(ctx: Context) -> None:
    """Step 16: reputation follows what customers experienced; trust drifts with rivalry and alliances."""
    arenas = defaultdict(set)
    for p in ctx.products.values():
        if p.status == "active":
            arenas[p.company_id].add(p.market_id)
        if p.sold_today:
            company = ctx.companies[p.company_id]
            company.reputation = round(company.reputation + 0.03 * (company.satisfaction - company.reputation), 3)
    for c in ctx.live_companies:
        if c.days_in_arrears:
            c.reputation = round(max(0.0, c.reputation - 1.5), 3)
        sales_team = sum(e.productivity for e in ctx.staff[c.id] if e.role == "sales")
        c.awareness = round(min(100.0, c.awareness + (100 - c.awareness) * min(0.12, 0.012 * sales_team)), 3)
        research = sum(e.productivity for e in ctx.staff[c.id] if e.role == "research")
        for p in ctx.products_of(c.id):  # rivals keep improving, so standing still means falling behind
            p.quality = round(min(98.0, max(5.0, p.quality + 0.12 * research * (1 - p.quality / 100) - 0.04)), 3)
    live = ctx.live_companies
    partners = {frozenset((p.company_a_id, p.company_b_id)) for p in ctx.partnerships}
    for i, one in enumerate(live):
        for two in live[i + 1 :]:
            link = ctx.relationship(one.id, two.id)
            drift = 0.02 * (50 - link.trust) - (0.35 if arenas[one.id] & arenas[two.id] else 0)
            link.trust = round(min(100.0, max(0.0, link.trust + drift + (0.6 if frozenset((one.id, two.id)) in partners else 0))), 2)


def record_snapshot(ctx: Context, finances: dict[int, CompanyFinance]) -> EconomySnapshot:
    """Step 19."""
    w, s = ctx.world, ctx.session
    spending, wages_paid, count = s.execute(
        select(
            func.coalesce(func.sum(case((Transaction.kind.in_(["sale", "incumbent_purchase"]), Transaction.amount), else_=0)), 0),
            func.coalesce(func.sum(case(((Transaction.kind == "wages") & (Transaction.payer_entity_id == ctx.government), Transaction.amount), else_=0)), 0),
            func.count(),
        ).where(Transaction.world_id == w.id, Transaction.day == ctx.day)
    ).one()
    employed, total, wage = s.execute(
        select(
            func.count().filter(Employee.status == "employed"), func.count(),
            func.avg(Employee.salary).filter(Employee.status == "employed"),
        ).where(Employee.world_id == w.id)
    ).one()
    markets = s.scalars(select(MarketPrice).where(MarketPrice.world_id == w.id, MarketPrice.day == ctx.day)).all()
    weights = {m.id: m.budget_weight for m in ctx.markets.values()}
    index = sum(weights[r.market_id] * float(r.average_price / ctx.markets[r.market_id].reference_price) for r in markets)
    index = 100 * index / (sum(weights[r.market_id] for r in markets) or 1)
    week_ago = s.scalar(select(EconomySnapshot).where(EconomySnapshot.world_id == w.id, EconomySnapshot.day == ctx.day - 7))
    gdp = money(Decimal(spending) + Decimal(wages_paid))
    live = ctx.live_companies
    households = s.scalar(
        text("select sum(b.balance) from bank_accounts b join entities e on e.id = b.entity_id where e.world_id = :w and e.kind = 'household'"),
        {"w": w.id},
    )
    row = EconomySnapshot(
        world_id=w.id, day=ctx.day, gdp=gdp, consumer_spending=spending,
        company_revenue=sum((f.revenue for f in finances.values()), ZERO),
        company_profit=sum((f.net_profit for f in finances.values()), ZERO),
        company_cash=sum((ctx.cash(c) for c in live), ZERO), company_valuation=sum((c.valuation for c in live), ZERO),
        government_cash=ctx.ledger.cash(ctx.government), household_cash=households or ZERO,
        outstanding_loans=ctx.ledger.balance(ctx.bank, "loans_receivable"), money_supply=ctx.ledger.money_supply(),
        average_wage=money(wage or 0), price_index=round(index, 3),
        inflation=round(index / week_ago.price_index - 1, 5) if week_ago and week_ago.price_index else 0.0,
        growth=round(float(gdp / week_ago.gdp) - 1, 5) if week_ago and week_ago.gdp else 0.0,
        unemployment=round(1 - employed / total, 5), confidence=w.confidence, active_companies=len(live), transactions=count,
        resource_prices={r.key: str(r.price) for r in ctx.resources.values()}, state_hash=state_hash(ctx),
    )
    s.add(row)
    return row


def state_hash(ctx: Context) -> str:
    """Checksum of the simulation state, free of database ids, so equal seeds can be compared across worlds."""
    names = {c.id: c.name for c in ctx.companies.values()}
    state = {
        "tick": ctx.tick,
        "world": [str(ctx.world.sales_tax_rate), str(ctx.world.corporate_tax_rate), str(ctx.world.base_interest_rate),
                  ctx.world.confidence, ctx.world.price_level],
        "companies": [
            [c.name, c.status, str(c.valuation), c.reputation, c.awareness, c.satisfaction, c.innovation, c.shares_outstanding,
             {k: str(v) for k, v in ctx.ledger.balances(c.entity_id).items() if v}]
            for c in ctx.companies.values()
        ],
        "products": [[p.name, names[p.company_id], str(p.price), p.quality, p.units_sold, p.rating] for p in ctx.products.values()],
        "resources": {r.key: str(r.price) for r in ctx.resources.values()},
        "households": [
            [name, str(balance), satisfaction]
            for name, balance, satisfaction in ctx.session.execute(
                text(
                    "select e.name, b.balance, c.satisfaction from customers c join entities e on e.id = c.entity_id "
                    "join bank_accounts b on b.entity_id = e.id where c.world_id = :w order by c.id"
                ),
                {"w": ctx.world.id},
            )
        ],
        "jobs": [
            [employer, role, count]
            for employer, role, count in ctx.session.execute(
                select(Employee.employer, Employee.role, func.count()).where(Employee.world_id == ctx.world.id)
                .group_by(Employee.employer, Employee.role).order_by(Employee.employer, Employee.role)
            )
        ],
    }
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def stake_value(ctx: Context, investor: Company) -> list[tuple[Investment, Company, Decimal]]:
    rows = ctx.session.scalars(
        select(Investment).where(Investment.investor_company_id == investor.id, Investment.book_value > 0).order_by(Investment.id)
    )
    out = []
    for stake in rows:
        target = ctx.companies[stake.target_company_id]
        out.append((stake, target, money(target.valuation * stake.shares / target.shares_outstanding)))
    return out


