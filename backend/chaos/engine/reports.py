"""Step 6: the private report each CEO decides from. Layout: docs/INTERFACES.md.

A report holds the company's own books and public information only. Competitors' cash, costs, stock, plans and
memories are never included; tests/unit check this."""

from collections import defaultdict
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select

from ..models import (
    Company,
    CompanyFinance,
    CompanyReport,
    EconomySnapshot,
    Employee,
    MarketPrice,
    NewsArticle,
    Property,
    Proposal,
    Transaction,
    Visit,
)
from ..money import ZERO, money
from . import closing, credit, labour, statements
from .actions import NEW_MARKET_FEE, OUTLET_FEE
from .context import Context
from .production import TIERS, labour_hours, material_price, unit_labour, unit_material_cost

REPORT_DAYS = 30  # older reports have served their purpose; decisions, finances and events stay for ever


def write_reports(ctx: Context) -> None:
    ctx.session.execute(delete(CompanyReport).where(CompanyReport.company_id.in_(ctx.companies), CompanyReport.day < ctx.day - REPORT_DAYS))
    public = public_information(ctx)
    for company in ctx.live_companies:
        ctx.session.add(CompanyReport(company_id=company.id, day=ctx.day, content=build_report(ctx, company, public)))


def build_report(ctx: Context, company: Company, public: dict[str, Any]) -> dict[str, Any]:
    ledger, entity = ctx.ledger, company.entity_id
    fixed = closing.daily_payroll(ctx, company) + closing.daily_rent(ctx, company) + closing.daily_overhead(ctx, company)
    cash = ctx.cash(company)
    owed = sum((ledger.owed(entity, c) for c in ("wages_payable", "accounts_payable", "tax_overdue")), ZERO)
    loans = credit.loans_of(ctx, company)
    names = {c.id: c.name for c in ctx.companies.values()}
    products = ctx.products_of(company.id)
    own_public = {
        **public,
        "competitors": [
            {**c, "trust": ctx.relationship(company.id, c["id"]).trust} for c in public["competitors"] if c["id"] != company.id
        ],
        "competitor_products": [p for p in public["competitor_products"] if p["company_id"] != company.id],
        "suppliers": _suppliers(ctx, company),
    }
    return {
        "day": ctx.day,
        "company": {
            "id": company.id, "name": company.name, "established": company.established, "status": company.status,
            "mission": company.mission, "strategy": company.strategy, "goals": company.goals,
            "home_region": ctx.regions[company.home_region_id].key if company.home_region_id else None,
            "focus_market": ctx.markets[company.focus_market_id].key if company.focus_market_id else None,
            "regions": sorted(ctx.regions[r].key for r in ctx.company_regions[company.id]),
            "reputation": round(company.reputation, 1), "awareness": round(company.awareness, 1),
            "satisfaction": round(company.satisfaction, 1), "innovation": round(company.innovation, 1),
            "valuation": str(company.valuation), "days_in_arrears": company.days_in_arrears,
        },
        "finance": {
            "cash": str(cash), "equity": str(ledger.equity(entity)),
            "total_assets": str(sum((ledger.balance(entity, c) for c in ("cash", "inventory", "investments", "goodwill")), ZERO)),
            "inventory_value": str(ledger.balance(entity, "inventory")), "loans_outstanding": str(ledger.owed(entity, "loans_payable")),
            "unpaid_obligations": str(owed), "tax_due": str(ledger.owed(entity, "tax_payable")),
            "credit_limit": str(credit.credit_limit(ctx, company)), "loan_daily_rate": str(credit.loan_rate(ctx, company)),
            "daily_fixed_costs": str(fixed), "runway_days": round(float(cash / fixed), 1) if fixed else None,
            "history": _history(ctx, company),
        },
        "products": _products(ctx, company, products),
        "operations": {
            "labour_hours_available": round(labour_hours(ctx, company), 1),
            "labour_hours_needed": round(sum(p.production_target * unit_labour(ctx.markets[p.market_id], p) for p in products), 1),
            "headcount": len(ctx.staff[company.id]), "headcount_capacity": ctx.headcount_capacity(company.id),
            "staff": _staff(ctx, company),
            "materials": [
                {"resource": ctx.resources[i.resource_id].key, "quantity": i.quantity, "value": str(i.total_cost)}
                for i in ctx.inventory_of(company.id) if i.resource_id and i.quantity
            ],
            "leases": [
                {"id": p.id, "kind": p.kind, "region": ctx.regions[p.region_id].key, "capacity": p.capacity, "daily_rent": str(p.daily_rent)}
                for p in ctx.leases[company.id]
            ],
        },
        "loans": [
            {"id": x.id, "outstanding": str(x.outstanding), "daily_rate": str(x.daily_rate),
             "days_left": max(0, x.start_day + x.term_days - ctx.day), "missed_payments": x.missed_payments}
            for x in loans
        ],
        "investments": [
            {"company_id": t.id, "company_name": t.name, "shares": s.shares, "percent": round(100 * s.shares / t.shares_outstanding, 2),
             "book_value": str(s.book_value), "current_value": str(v)}
            for s, t, v in statements.stake_value(ctx, company)
        ],
        "contracts": [
            {"supplier_id": c.supplier_id, "supplier": s.name, "resource": ctx.resources[s.resource_id].key,
             "discount_pct": c.discount_pct, "daily_volume": c.daily_volume, "end_day": c.end_day}
            for c in ctx.contracts if c.company_id == company.id for s in ctx.suppliers if s.id == c.supplier_id
        ],
        "partnerships": [
            {"company_id": other, "company_name": names[other], "kind": p.kind, "end_day": p.end_day}
            for p in ctx.partnerships if company.id in (p.company_a_id, p.company_b_id)
            for other in [p.company_b_id if p.company_a_id == company.id else p.company_a_id]
        ],
        "visits": _visits(ctx, company),
        **_proposals(ctx, company, names),
        "public": own_public,
        "costs": {
            "launch": {tier: str(values[0]) for tier, values in TIERS.items()}, "outlet_fee": str(OUTLET_FEE),
            "hiring_fee": str(labour.HIRING_FEE), "new_market_fee": str(NEW_MARKET_FEE),
        },
    }


def _visits(ctx: Context, company: Company) -> list[dict[str, Any]]:
    """What the CEO saw and heard outside the company in the last week."""
    rows = ctx.session.scalars(
        select(Visit).where(Visit.company_id == company.id, Visit.day >= ctx.day - 7, Visit.status == "completed",
                            Visit.kind.in_(["supplier", "meeting", "observe", "look"])).order_by(Visit.id)
    )
    return [{"day": v.day, "kind": v.kind, "purpose": v.purpose, "outcome": v.outcome} for v in rows]


def _history(ctx: Context, company: Company) -> list[dict[str, Any]]:
    rows = ctx.session.scalars(
        select(CompanyFinance).where(CompanyFinance.company_id == company.id, CompanyFinance.day >= ctx.day - 14)
        .order_by(CompanyFinance.day)
    )
    fields = ("revenue", "cost_of_goods", "wages", "rent", "marketing", "research", "interest", "taxes", "net_profit", "cash")
    return [
        {"day": r.day, **{f: str(getattr(r, f)) for f in fields}, "units_sold": r.units_sold, "market_share": r.market_share}
        for r in rows
    ]


def _products(ctx: Context, company: Company, products: list) -> list[dict[str, Any]]:
    week = {
        product_id: (int(units or 0), amount) for product_id, units, amount in ctx.session.execute(
            select(Transaction.product_id, func.sum(Transaction.quantity), func.sum(Transaction.amount))
            .where(Transaction.payee_entity_id == company.entity_id, Transaction.kind == "sale", Transaction.day >= ctx.day - 7)
            .group_by(Transaction.product_id)
        )
    }
    out = []
    for p in products:
        market = ctx.markets[p.market_id]
        units, revenue = week.get(p.id, (0, ZERO))
        out.append(
            {
                "id": p.id, "name": p.name, "market": market.key, "tier": p.tier, "price": str(p.price), "quality": round(p.quality, 1),
                "rating": round(p.rating, 2), "rating_count": p.rating_count, "stock": ctx.stock(company.id, product_id=p.id).quantity,
                "production_target": p.production_target, "produced_yesterday": p.produced_today, "sold_yesterday": p.sold_today,
                "unmet_demand_yesterday": p.unmet_demand, "sold_last_7_days": units, "revenue_last_7_days": str(revenue),
                "unit_material_cost": str(money(unit_material_cost(ctx, market, p.tier))),
                "labour_hours_per_unit": round(unit_labour(market, p), 3), "launched_day": p.launched_day,
            }
        )
    return out


def _staff(ctx: Context, company: Company) -> list[dict[str, Any]]:
    groups: dict[str, list[Employee]] = defaultdict(list)
    for e in ctx.staff[company.id]:
        groups[e.role or "staff"].append(e)
    return [
        {"role": role, "count": len(team), "average_salary": str(money(sum((e.salary for e in team), ZERO) / len(team)))}
        for role, team in sorted(groups.items())
    ]


def _proposals(ctx: Context, company: Company, names: dict[int, str]) -> dict[str, Any]:
    received = ctx.session.scalars(
        select(Proposal).where(Proposal.to_company_id == company.id, Proposal.status == "pending").order_by(Proposal.id)
    )
    sent = ctx.session.scalars(
        select(Proposal).where(Proposal.from_company_id == company.id, Proposal.day >= ctx.day - 14).order_by(Proposal.id)
    )
    return {
        "proposals_received": [
            {"id": p.id, "kind": p.kind, "from_company_id": p.from_company_id, "from_company_name": names[p.from_company_id],
             "amount": str(p.amount), "terms": p.terms, "message": p.message, "day": p.day,
             "trust": ctx.relationship(company.id, p.from_company_id).trust}
            for p in received
        ],
        "proposals_sent": [
            {"id": p.id, "kind": p.kind, "to_company_id": p.to_company_id, "to_company_name": names[p.to_company_id],
             "amount": str(p.amount), "status": p.status, "day": p.day}
            for p in sent
        ],
    }


def _suppliers(ctx: Context, company: Company) -> list[dict[str, Any]]:
    out = []
    for s in ctx.suppliers:
        price, available = material_price(ctx, company, s)
        out.append({"id": s.id, "name": s.name, "resource": ctx.resources[s.resource_id].key, "region": ctx.regions[s.region_id].key,
                    "unit_price": str(price), "available_today": available})
    return out


def public_information(ctx: Context) -> dict[str, Any]:
    s, w = ctx.session, ctx.world
    yesterday = {
        r.market_id: r for r in s.scalars(select(MarketPrice).where(MarketPrice.world_id == w.id, MarketPrice.day == ctx.day - 1))
    }
    macro = s.scalar(select(EconomySnapshot).where(EconomySnapshot.world_id == w.id, EconomySnapshot.day == ctx.day - 1))
    unemployed, median = s.execute(
        select(func.count(), func.percentile_cont(0.5).within_group(Employee.salary_expectation))
        .where(Employee.world_id == w.id, Employee.status == "unemployed")
    ).one()
    average_salary = s.scalar(select(func.avg(Employee.salary)).where(Employee.world_id == w.id, Employee.status == "employed"))
    vacant = s.execute(
        select(Property.kind, Property.region_id, func.count(), func.min(Property.daily_rent), func.max(Property.capacity))
        .where(Property.world_id == w.id, Property.tenant_company_id.is_(None))
        .group_by(Property.kind, Property.region_id).order_by(Property.region_id, Property.kind)
    ).all()
    active: dict[int, list] = defaultdict(list)
    for p in ctx.products.values():
        if p.status == "active":
            active[p.company_id].append(p)
    markets = []
    for m in ctx.markets.values():
        row = yesterday.get(m.id)
        markets.append(
            {
                "key": m.key, "name": m.name, "description": m.description,
                "reference_price": str(money(float(m.reference_price) * w.price_level)),
                "average_price": str(row.average_price if row else m.reference_price), "units_sold_yesterday": row.units_sold if row else 0,
                "company_revenue_yesterday": str(row.company_revenue if row else ZERO),
                "incumbent_revenue_yesterday": str(row.incumbent_revenue if row else ZERO),
                "products_offered": row.products_offered if row else 0, "demand_index": m.demand_index, "budget_weight": m.budget_weight,
                "recipe": m.recipe, "labour_hours": m.labour_hours, "unit_material_cost": str(money(unit_material_cost(ctx, m, "standard"))),
                "perishable": m.perishable, "opened_day": m.opened_day,
                "brands": [{"name": b.name, "price": str(ctx.brand_price(m, b))} for b in ctx.brands[m.id]],
            }
        )
    established = [c for c in ctx.live_companies if c.established]
    return {
        "economy": {
            "price_level": w.price_level, "confidence": w.confidence, "base_interest_rate": str(w.base_interest_rate),
            "sales_tax_rate": str(w.sales_tax_rate), "corporate_tax_rate": str(w.corporate_tax_rate),
            "unemployment": macro.unemployment if macro else None, "average_salary": str(money(average_salary or 0)),
        },
        "markets": markets,
        "competitors": [
            {"id": c.id, "name": c.name, "ceo": ctx.ceos[c.ceo_id].name, "status": c.status, "valuation": str(c.valuation),
             "reputation": round(c.reputation, 1), "markets": sorted({ctx.markets[p.market_id].key for p in active[c.id]}),
             "regions": sorted(ctx.regions[r].key for r in ctx.company_regions[c.id])}
            for c in established
        ],
        "competitor_products": [
            {"company_id": c.id, "company_name": c.name, "name": p.name, "market": ctx.markets[p.market_id].key, "tier": p.tier,
             "price": str(p.price), "rating": round(p.rating, 2), "rating_count": p.rating_count}
            for c in established for p in active[c.id]
        ],
        "resources": [{"key": r.key, "name": r.name, "price": str(r.price), "base_price": str(r.base_price)} for r in ctx.resources.values()],
        "regions": [
            {"key": r.key, "name": r.name, "city": r.city, "description": r.description, "population_share": r.population_share,
             "income_index": r.income_index, "rent_index": r.rent_index}
            for r in ctx.regions.values()
        ],
        "vacant_properties": [
            {"kind": kind, "region": ctx.regions[region].key, "count": count, "lowest_rent": str(rent), "capacity": capacity}
            for kind, region, count, rent, capacity in vacant
        ],
        "labour": {"unemployed": unemployed, "median_expectation": str(money(Decimal(str(median or 0))))},
        "events": [{"title": e.title, "description": e.description, "kind": e.kind, "end_day": e.end_day} for e in ctx.active_world_events],
        "headlines": list(
            s.scalars(
                select(NewsArticle.headline).where(NewsArticle.world_id == w.id, NewsArticle.day == ctx.day - 1)
                .order_by(NewsArticle.importance.desc(), NewsArticle.id).limit(10)
            )
        ),
    }
