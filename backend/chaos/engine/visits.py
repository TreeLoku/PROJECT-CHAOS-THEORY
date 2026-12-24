"""Where a CEO goes during the day, and why.

Visits are planned at hour 06 from the decisions the CEO really took. Talks with a supplier or another CEO take effect when the visit ends;
every other visit follows something that was already carried out. A free CEO looks at a rival's shop or goes over the books.
A visit never claims more than the engine did, and its text never names a real company."""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select

from ..models import Company, DecisionAction, Product, Property, Proposal, Visit
from .context import Context

TALKS = ("negotiate_supplier", "propose_partnership", "propose_investment", "propose_acquisition", "visit_business")
FIRST_HOUR, LAST_HOUR = 9, 17  # when a visit may start; each lasts an hour and is followed by two hours to travel in
TRAVEL = 2
MAX_VISITS = 3
NETWORK_PAUSE = 7  # days before another courtesy call builds trust again

OWN_SITE = {
    "hire": "interview staff", "dismiss": "let people go", "adjust_salaries": "review salaries",
    "invest_research": "follow the research", "create_product": "launch a product", "discontinue_product": "end a product",
    "set_price": "change prices", "set_production": "plan production", "buy_materials": "order materials",
    "set_strategy": "set the course", "pay_dividend": "pay a dividend", "end_lease": "give up premises",
}


@dataclass(slots=True)
class Plan:
    """A visit that still needs an hour."""

    company: Company
    kind: str
    purpose: str
    target: dict[str, Any]
    other: Company | None = None
    row: DecisionAction | None = None
    proposal_id: int | None = None
    outcome: str | None = None  # known already, unless the visit decides it
    details: list[str] = field(default_factory=list)


def home_property(ctx: Context, company: Company) -> Property | None:
    """The main site: the oldest workplace in the home region."""
    sites = [p for p in ctx.leases.get(company.id, []) if p.kind != "outlet"]
    return min(sites, key=lambda p: (p.region_id != company.home_region_id, p.leased_day or 0, p.id), default=None)


def shop(ctx: Context, visitor: Company, owner: Company) -> Property | None:
    """The owner's outlet nearest to the visitor, or else its main site."""
    outlets = [p for p in ctx.leases.get(owner.id, []) if p.kind == "outlet"]
    return min(outlets, key=lambda p: (p.region_id != visitor.home_region_id, p.id), default=None) or home_property(ctx, owner)


def result_of(row: DecisionAction) -> str:
    text = row.detail or row.status
    return text[:1].upper() + text[1:] if row.status == "executed" else f"No result: {text}"


# Planning


def plan_day(ctx: Context, done: list, talks: list) -> list:
    """Give every visit an hour. Returns the talks that found none, which the caller settles at once."""
    busy: dict[int, set[int]] = defaultdict(set)
    planned: dict[int, int] = defaultdict(int)
    without_hour = []
    for order in talks:
        plan = _talk(ctx, order.company, order.action, order.row) if order.company.established else None
        if plan is None or not _schedule(ctx, plan, busy, planned):
            without_hour.append(order)
    for plan in _follow_ups(ctx, done):
        _schedule(ctx, plan, busy, planned)
    for company in ctx.live_companies:
        if company.established and not planned[company.id]:
            _schedule(ctx, _free_hour(ctx, company), busy, planned)
    ctx.session.flush()
    return without_hour


def _schedule(ctx: Context, plan: Plan | None, busy: dict[int, set[int]], planned: dict[int, int]) -> bool:
    if plan is None or planned[plan.company.id] >= MAX_VISITS:
        return False
    people = [plan.company.id] + ([plan.other.id] if plan.other else [])
    hours = [h for h in range(FIRST_HOUR, LAST_HOUR + 1) if all(abs(h - b) > TRAVEL for p in people for b in busy[p])]
    if not hours:
        return False
    start = ctx.rng("visit", ctx.ceos[plan.company.ceo_id].name, planned[plan.company.id]).choice(hours)
    for person in people:
        busy[person].add(start)
    planned[plan.company.id] += 1
    midnight = (ctx.day - 1) * 24
    ctx.session.add(
        Visit(
            world_id=ctx.world.id, day=ctx.day, company_id=plan.company.id, ceo_id=plan.company.ceo_id, kind=plan.kind,
            start_tick=midnight + start, end_tick=midnight + start + 1, other_company_id=plan.other.id if plan.other else None,
            decision_action_id=plan.row.id if plan.row else None, proposal_id=plan.proposal_id, purpose=plan.purpose,
            status="planned", result=plan.outcome, **plan.target,
        )
    )
    return True


def _talk(ctx: Context, company: Company, action: Any, row: DecisionAction) -> Plan | None:
    if action.type == "negotiate_supplier":
        supplier = next((s for s in ctx.suppliers if s.id == action.supplier_id), None)
        if supplier is None:
            return None
        material = ctx.resources[supplier.resource_id].name.lower()
        return Plan(company, "supplier", f"Negotiate a contract for {material}", {"supplier_id": supplier.id}, row=row)
    other = ctx.companies.get(action.company_id)
    if other is None or other is company or not other.established or other not in ctx.live_companies:
        return None
    if action.type == "visit_business" and action.purpose == "observe":
        site = shop(ctx, company, other)
        return Plan(company, "observe", f"See what {other.name} offers", {"property_id": site.id}, row=row) if site else None
    site = home_property(ctx, other)
    subject = {
        "propose_partnership": "Propose a partnership to", "propose_investment": "Offer to invest in",
        "propose_acquisition": "Offer to buy", "visit_business": "Get to know the people behind",
    }[action.type]
    return Plan(company, "meeting", f"{subject} {other.name}", {"property_id": site.id}, other=other, row=row) if site else None


def _follow_ups(ctx: Context, done: list) -> list[Plan]:
    """Visits that follow what was decided this morning, one per place."""
    plans: dict[tuple, Plan] = {}
    own: dict[int, list] = defaultdict(list)
    for order in done:
        company, action, row = order.company, order.action, order.row
        if company not in ctx.live_companies:
            continue
        plan = None
        if action.type in ("take_loan", "repay_loan"):
            plan = Plan(company, "bank", "Speak to the bank about a loan", {"institution": "bank"}, row=row)
        elif action.type == "open_market":
            plan = Plan(company, "city_hall", f"Register the {action.name} market", {"institution": "city_hall"}, row=row)
        elif action.type in ("establish_company", "lease_property", "expand_region") and row.status == "executed":
            leased = [p for p in ctx.leases[company.id] if p.leased_day == ctx.day and (p.kind == "outlet") == (action.type == "expand_region")]
            if leased:
                new = max(leased, key=lambda p: p.id)
                plan = Plan(company, "premises", f"Inspect {new.name}", {"property_id": new.id}, row=row)
        elif action.type == "respond_proposal":
            plan = _answer(ctx, company, action, row)
        elif action.type == "launch_marketing":
            outlet = next((p for p in ctx.leases[company.id] if p.kind == "outlet"), None)
            target: dict[str, Any] = {"property_id": outlet.id} if outlet else {"region_id": company.home_region_id}
            if company.home_region_id:
                plan = Plan(company, "campaign", "Follow the campaign on the shop floor", target, row=row)
        elif action.type in OWN_SITE and row.status == "executed":
            own[company.id].append(order)
        if plan:
            known = plans.setdefault((company.id, plan.kind, *plan.target.items()), plan)
            known.details.append(result_of(row))
    for company_id, orders in own.items():
        company, site = ctx.companies[company_id], home_property(ctx, ctx.companies[company_id])
        if site:
            tasks = list(dict.fromkeys(OWN_SITE[o.action.type] for o in orders))
            purpose = tasks[0][:1].upper() + ", ".join(tasks)[1:]
            plans[company_id, "own_site"] = Plan(
                company, "own_site", purpose[:300], {"property_id": site.id}, row=orders[0].row, details=[result_of(o.row) for o in orders])
    for plan in plans.values():
        plan.outcome = ". ".join(plan.details)[:600]
    return list(plans.values())


def _answer(ctx: Context, company: Company, action: Any, row: DecisionAction) -> Plan | None:
    offer = ctx.session.get(Proposal, action.proposal_id)
    if offer is None or offer.to_company_id != company.id:
        return None
    sender = ctx.companies[offer.from_company_id]
    site = home_property(ctx, sender)
    if site is None or sender not in ctx.live_companies:
        return None
    verb = "Settle" if offer.status == "accepted" else "Answer"
    return Plan(company, "meeting", f"{verb} the {offer.kind} offer of {sender.name}", {"property_id": site.id}, other=sender, row=row,
                proposal_id=offer.id)


def _free_hour(ctx: Context, company: Company) -> Plan | None:
    """No decision asked for a visit today. Competitive CEOs look at rivals; careful ones stay with the figures."""
    ceo = ctx.ceos[company.ceo_id]
    rng = ctx.rng("free-hour", ceo.name)
    site = home_property(ctx, company)
    if site is None:
        return None
    look = 0.15 + 0.5 * ceo.competitiveness / 100 + 0.2 * ceo.innovation / 100 - 0.25 * ceo.financial_discipline / 100
    if rng.random() < look:
        rivals = [c for c in ctx.live_companies if c is not company and c.established and ctx.products_of(c.id) and shop(ctx, company, c)]
        same_field = [c for c in rivals if c.focus_market_id == company.focus_market_id] or rivals
        if same_field:
            rival = rng.choice(same_field)
            place = shop(ctx, company, rival)
            assert place is not None
            return Plan(company, "look", f"See what {rival.name} offers", {"property_id": place.id},
                        outcome=f"Saw {', '.join(f'{_describe(ctx, p)} at €{p.price}' for p in ctx.products_of(rival.id)[:3])}")
        return Plan(company, "look", "See what the established brands ask", {"region_id": company.home_region_id},
                    outcome="Compared the prices in the arcade")
    return Plan(company, "books", "Go over the books", {"property_id": site.id}, outcome=f"€{ctx.cash(company):,.0f} in cash this morning")


# During the day


def carry_on(ctx: Context, settle: Callable[[Visit], DecisionAction | None]) -> None:
    """Start and end the visits of this hour. `settle` lets a talk take effect."""
    if ctx.hour < FIRST_HOUR or ctx.hour > LAST_HOUR + 1:
        return
    visits = ctx.session.scalars(
        select(Visit)
        .where(Visit.world_id == ctx.world.id, Visit.day == ctx.day, Visit.status.in_(["planned", "under_way"]))
        .order_by(Visit.end_tick, Visit.id)
    ).all()
    for visit_id, start, end in [(v.id, v.start_tick, v.end_tick) for v in visits]:
        visit = ctx.session.get_one(Visit, visit_id)
        if ctx.companies[visit.company_id] not in ctx.live_companies:
            settle(visit)  # refuses what was still open
            visit.status, visit.outcome = "cancelled", "The company was no longer in business"
        elif end <= ctx.tick:
            result = visit.result
            if result is None:
                row = settle(visit)
                result = result_of(row) if row else "The meeting did not take place"
                visit = ctx.session.get_one(Visit, visit_id)
                visit.proposal_id = _offer_made(ctx, visit) if row and row.status == "executed" else None
            visit.status, visit.outcome = "completed", result[:600]
        elif start <= ctx.tick:
            visit.status = "under_way"


def _offer_made(ctx: Context, visit: Visit) -> int | None:
    return ctx.session.scalar(
        select(func.max(Proposal.id)).where(
            Proposal.from_company_id == visit.company_id, Proposal.to_company_id == visit.other_company_id, Proposal.day == ctx.day)
    ) if visit.other_company_id else None


def _describe(ctx: Context, product: Product) -> str:
    """Without the name its maker gave it: outcomes are read by other CEOs and stay in the engine's own words."""
    return f"{product.tier} {ctx.markets[product.market_id].name.lower()}"


def observe(ctx: Context, other: Company) -> str:
    """What anyone in the shop can see and try out."""
    seen = [
        f"{_describe(ctx, p)}: €{p.price}, quality {p.quality:.0f}, {ctx.stock(other.id, product_id=p.id).quantity} in stock, {p.sold_today} sold today"
        for p in ctx.products_of(other.id)
    ]
    return f"{other.name} sells " + "; ".join(seen) if seen else f"{other.name} has nothing on the shelves"


def network(ctx: Context, company: Company, other: Company) -> str:
    recent = ctx.session.scalar(
        select(func.count()).select_from(Visit).join(DecisionAction, DecisionAction.id == Visit.decision_action_id).where(
            Visit.company_id == company.id, Visit.other_company_id == other.id, Visit.status == "completed",
            Visit.day > ctx.day - NETWORK_PAUSE, DecisionAction.type == "visit_business",
        )
    )
    if recent:
        return f"a friendly talk with {other.name}, so soon after the last one that it changed little"
    ctx.adjust_trust(company.id, other.id, 2)
    return f"a good talk with {other.name}; the two companies trust each other a little more"
