"""Agreements between companies: partnerships, investments and acquisitions. The recipient always decides."""

from decimal import Decimal

from sqlalchemy import select

from ..agents import schemas as a
from ..ledger.service import Line, Movement
from ..models import (
    Company,
    CompanyRegion,
    Investment,
    Loan,
    Partnership,
    Proposal,
    Shareholder,
    SupplierContract,
)
from ..money import ZERO, allocate
from . import statements
from .context import LIVE, Context
from .refusal import Refused, short_of_cash

PARTNERSHIP_DAYS = 30
MAX_STAKE = Decimal("0.49")


def other_company(ctx: Context, company: Company, company_id: int) -> Company:
    other = ctx.companies.get(company_id)
    if other is None or other.id == company.id or other.status not in LIVE or not other.established:
        raise Refused(f"company {company_id} is not a company you can deal with")
    return other


def _propose(
    ctx: Context, company: Company, other: Company, kind: str, amount: Decimal, message: str, terms: dict | None = None
) -> str:
    if not company.established:
        raise Refused("the company has not been established yet")
    duplicate = ctx.session.scalar(
        select(Proposal.id).where(
            Proposal.from_company_id == company.id, Proposal.to_company_id == other.id, Proposal.kind == kind,
            Proposal.status == "pending",
        )
    )
    if duplicate:
        raise Refused("you already have an offer like this waiting for an answer")
    ctx.session.add(
        Proposal(
            world_id=ctx.world.id, kind=kind, from_company_id=company.id, to_company_id=other.id, amount=amount,
            terms=terms or {}, message=message, day=ctx.day, status="pending",
        )
    )
    ctx.session.flush()
    return f"offer sent to {other.name}"


def propose_partnership(ctx: Context, company: Company, act: a.ProposePartnership) -> str:
    other = other_company(ctx, company, act.company_id)
    if any({company.id, other.id} == {p.company_a_id, p.company_b_id} and p.kind == act.kind for p in ctx.partnerships):
        raise Refused("you already have this partnership")
    return _propose(ctx, company, other, "partnership", ZERO, act.message, {"kind": act.kind, "days": PARTNERSHIP_DAYS})


def propose_investment(ctx: Context, company: Company, act: a.ProposeInvestment) -> str:
    other = other_company(ctx, company, act.company_id)
    if ctx.cash(company) < act.amount:
        raise short_of_cash(act.amount, ctx.cash(company))
    if act.amount < 100:
        raise Refused("an investment must be at least €100")
    return _propose(ctx, company, other, "investment", act.amount, act.message)


def propose_acquisition(ctx: Context, company: Company, act: a.ProposeAcquisition) -> str:
    other = other_company(ctx, company, act.company_id)
    if ctx.cash(company) < act.amount:
        raise short_of_cash(act.amount, ctx.cash(company))
    return _propose(ctx, company, other, "acquisition", act.amount, act.message)


def respond_proposal(ctx: Context, company: Company, act: a.RespondProposal) -> str:
    offer = ctx.session.get(Proposal, act.proposal_id)
    if offer is None or offer.to_company_id != company.id or offer.status != "pending":
        raise Refused(f"proposal {act.proposal_id} is not waiting for your answer")
    sender = ctx.companies[offer.from_company_id]
    offer.resolved_day = ctx.day
    if not act.accept:
        offer.status = "rejected"
        ctx.adjust_trust(company.id, sender.id, -2)
        return f"declined {sender.name}"
    if sender.status not in LIVE:
        raise Refused(f"{sender.name} no longer operates", failed=True)
    offer.status = "accepted"
    return {"partnership": _partner, "investment": _invest, "acquisition": _acquire}[offer.kind](ctx, sender, company, offer)


def _partner(ctx: Context, sender: Company, company: Company, offer: Proposal) -> str:
    kind = offer.terms["kind"]
    if any({company.id, sender.id} == {p.company_a_id, p.company_b_id} and p.kind == kind for p in ctx.partnerships):
        raise Refused("this partnership already exists", failed=True)
    deal = Partnership(
        world_id=ctx.world.id, company_a_id=min(sender.id, company.id), company_b_id=max(sender.id, company.id), kind=kind,
        start_day=ctx.day, end_day=ctx.day + PARTNERSHIP_DAYS,
    )
    ctx.session.add(deal)
    ctx.partnerships.append(deal)
    ctx.adjust_trust(sender.id, company.id, 12)
    label = "marketing" if kind == "co_marketing" else "purchasing"
    ctx.event("partnership", "deal", f"{sender.name} and {company.name} join forces",
              f"The two companies agree a {PARTNERSHIP_DAYS}-day {label} partnership.", major=True, company=sender, other=company)
    return f"{label} partnership with {sender.name}"


def _invest(ctx: Context, investor: Company, target: Company, offer: Proposal) -> str:
    """New shares at the target's valuation, but never below its net assets. Founders keep a majority. The cash goes to the target company."""
    amount = offer.amount
    if ctx.cash(investor) < amount:
        raise Refused(f"{investor.name} can no longer fund its offer", failed=True)
    valuation = max(target.valuation, statements.net_assets(ctx, target), Decimal(1000))
    shares = int(amount / valuation * target.shares_outstanding)
    held = holding(ctx, target, investor.entity_id)
    issued = target.shares_outstanding + shares
    owned_after = Decimal((held.shares if held else 0) + shares) / issued
    outsiders = sum(h.shares for h in holders(ctx, target) if h.holder_entity_id != target.founder_entity_id)
    if shares < 1:
        raise Refused("the amount is too small to buy a share", failed=True)
    if Decimal(outsiders + shares) / issued > MAX_STAKE:
        raise Refused("investors may own at most 49% together; more needs an acquisition offer", failed=True)
    ctx.ledger.post(
        "investment", f"{investor.name} invests in {target.name}",
        [
            Line(investor.entity_id, "investments", amount), Line(investor.entity_id, "cash", -amount),
            Line(target.entity_id, "cash", amount), Line(target.entity_id, "capital", -amount),
        ],
        [Movement(investor.entity_id, target.entity_id, amount, "investment")],
    )
    target.shares_outstanding += shares
    if held:
        held.shares += shares
    else:
        ctx.session.add(Shareholder(company_id=target.id, holder_entity_id=investor.entity_id, shares=shares))
    ctx.session.add(
        Investment(
            world_id=ctx.world.id, investor_company_id=investor.id, target_company_id=target.id, kind="stake", day=ctx.day,
            amount=amount, shares=shares, book_value=amount,
        )
    )
    ctx.session.flush()
    ctx.adjust_trust(investor.id, target.id, 10)
    ctx.event("investment", "deal", f"{investor.name} buys into {target.name}",
              f"It pays €{amount:,.0f} and now owns {owned_after:.1%}.", major=True, company=investor, other=target,
              amount=str(amount), stake=str(round(owned_after, 4)))
    return f"{investor.name} invested €{amount:,.2f}"


def holding(ctx: Context, target: Company, holder_entity: int) -> Shareholder | None:
    return ctx.session.scalar(
        select(Shareholder).where(Shareholder.company_id == target.id, Shareholder.holder_entity_id == holder_entity)
    )


def holders(ctx: Context, target: Company) -> list[Shareholder]:
    return list(
        ctx.session.scalars(
            select(Shareholder).where(Shareholder.company_id == target.id, Shareholder.shares > 0).order_by(Shareholder.id)
        )
    )


def distribute_to_shareholders(ctx: Context, company: Company, amount: Decimal, kind: str) -> None:
    rows = holders(ctx, company)
    parts = allocate(amount, [Decimal(r.shares) for r in rows])
    ctx.distribute(company.entity_id, [(r.holder_entity_id, p) for r, p in zip(rows, parts, strict=True)],
                   "dividends_paid", "income", kind, f"{kind.capitalize()} by {company.name}")


def write_off_stakes(ctx: Context, target: Company) -> None:
    """Close every stake in `target`. Cash already received was booked as income, so the full book value is expensed."""
    stakes = ctx.session.scalars(
        select(Investment).where(Investment.target_company_id == target.id, Investment.kind == "stake", Investment.book_value > 0)
        .order_by(Investment.id)
    )
    for stake in stakes:
        entity = ctx.companies[stake.investor_company_id].entity_id
        ctx.ledger.post("stake_closed", f"Stake in {target.name} closed",
                        [Line(entity, "losses", stake.book_value), Line(entity, "investments", -stake.book_value)])
        stake.book_value = ZERO
    for row in holders(ctx, target):
        row.shares = 0


def _acquire(ctx: Context, buyer: Company, target: Company, offer: Proposal) -> str:
    """The buyer pays the target's shareholders and takes over everything it owns and owes."""
    price = offer.amount
    rows = holders(ctx, target)
    parts = allocate(price, [Decimal(r.shares) for r in rows])
    outside = [(r.holder_entity_id, p) for r, p in zip(rows, parts, strict=True) if r.holder_entity_id != buyer.entity_id and p > 0]
    cost = sum((p for _, p in outside), ZERO)
    if ctx.cash(buyer) < cost:
        raise Refused(f"{buyer.name} can no longer fund its offer", failed=True)
    if holding(ctx, buyer, target.entity_id) and holding(ctx, buyer, target.entity_id).shares > 0:  # type: ignore[union-attr]
        raise Refused("the target owns shares in the buyer", failed=True)
    ctx.distribute(buyer.entity_id, outside, "goodwill", "income", "acquisition", f"{buyer.name} acquires {target.name}")
    for stake in ctx.session.scalars(
        select(Investment).where(
            Investment.investor_company_id == buyer.id, Investment.target_company_id == target.id, Investment.book_value > 0
        )
    ):  # an earlier stake becomes part of the purchase price
        ctx.ledger.post("stake_converted", f"Earlier stake in {target.name}",
                        [Line(buyer.entity_id, "goodwill", stake.book_value), Line(buyer.entity_id, "investments", -stake.book_value)])
        stake.book_value = ZERO
    ctx.session.flush()
    write_off_stakes(ctx, target)
    _merge_books(ctx, buyer, target)

    for stock in ctx.inventory_of(target.id):
        if stock.product_id:
            stock.company_id = buyer.id
            ctx._inventory["product", buyer.id, stock.product_id] = ctx._inventory.pop(("product", target.id, stock.product_id))
        else:
            mine = ctx.stock(buyer.id, resource_id=stock.resource_id)
            mine.quantity += stock.quantity
            mine.total_cost += stock.total_cost
            stock.quantity, stock.total_cost = 0, ZERO
    for product in ctx.products_of(target.id):
        product.company_id = buyer.id
    for person in list(ctx.staff[target.id]):
        person.company_id = buyer.id
        ctx.staff[buyer.id].append(person)
    ctx.staff[target.id].clear()
    for place in ctx.leases.pop(target.id, []):
        place.tenant_company_id = buyer.id
        ctx.leases[buyer.id].append(place)
    for region_id in sorted(ctx.company_regions[target.id] - ctx.company_regions[buyer.id]):
        ctx.session.add(CompanyRegion(company_id=buyer.id, region_id=region_id, opened_day=ctx.day))
        ctx.company_regions[buyer.id].add(region_id)
    for model, column in ((Loan, Loan.company_id),):
        for row in ctx.session.scalars(select(model).where(column == target.id, model.status == "active")):
            row.company_id = buyer.id
    for stake in ctx.session.scalars(
        select(Investment).where(Investment.investor_company_id == target.id, Investment.book_value > 0)
    ):
        stake.investor_company_id = buyer.id
    _move_shareholdings(ctx, target.entity_id, buyer.entity_id)
    end_agreements(ctx, target)
    buyer.awareness = round(max(buyer.awareness, min(100.0, buyer.awareness + 0.4 * target.awareness)), 3)
    buyer.reputation = round((buyer.reputation * 2 + target.reputation) / 3, 3)
    buyer.days_in_arrears = max(buyer.days_in_arrears, target.days_in_arrears)
    target.status, target.closed_day, target.acquired_by_company_id = "acquired", ctx.day, buyer.id
    target.valuation, target.days_in_arrears = ZERO, 0
    ctx.agents[target.id].status = "retired"
    ctx.session.add(
        Investment(
            world_id=ctx.world.id, investor_company_id=buyer.id, target_company_id=target.id, kind="acquisition",
            day=ctx.day, amount=price, shares=target.shares_outstanding, book_value=ZERO,
        )
    )
    ctx.session.flush()
    ctx.event("acquisition", "deal", f"{buyer.name} acquires {target.name} for €{price:,.0f}",
              f"{ctx.ceos[target.ceo_id].name} hands over the keys. Products, staff and debts move to {buyer.name}.",
              major=True, company=buyer, other=target, amount=str(price))
    return f"sold to {buyer.name} for €{price:,.2f}"


def _merge_books(ctx: Context, buyer: Company, target: Company) -> None:
    """Move every balance-sheet account across at book value; the difference to equity lands in goodwill."""
    lines = []
    ledger = ctx.ledger
    assets = ("cash", "inventory", "investments", "goodwill")
    liabilities = ("wages_payable", "tax_payable", "tax_overdue", "accounts_payable", "loans_payable")
    net = ZERO
    for code in assets + liabilities:
        balance = ledger.balance(target.entity_id, code)
        if balance:
            lines += [Line(target.entity_id, code, -balance), Line(buyer.entity_id, code, balance)]
            net += balance
    if not lines:
        return
    lines += [Line(target.entity_id, "capital", net), Line(buyer.entity_id, "goodwill", -net)]
    cash = ledger.cash(target.entity_id)
    moves = [Movement(target.entity_id, buyer.entity_id, cash, "merger")] if cash else []
    ledger.post("merger", f"{target.name} merges into {buyer.name}", lines, moves)
    if ledger.balance(buyer.entity_id, "goodwill") < 0:  # bought below book value: the difference is a gain
        bargain = -ledger.balance(buyer.entity_id, "goodwill")
        ledger.post("bargain_purchase", f"Gain on {target.name}",
                    [Line(buyer.entity_id, "goodwill", bargain), Line(buyer.entity_id, "income", -bargain)])


def _move_shareholdings(ctx: Context, old_entity: int, new_entity: int) -> None:
    for row in ctx.session.scalars(
        select(Shareholder).where(Shareholder.holder_entity_id == old_entity, Shareholder.shares > 0)
    ).all():
        company = ctx.companies[row.company_id]
        mine = holding(ctx, company, new_entity)
        if mine:
            mine.shares += row.shares
            row.shares = 0
        else:
            row.holder_entity_id = new_entity


def end_agreements(ctx: Context, company: Company) -> None:
    for contract in ctx.session.scalars(
        select(SupplierContract).where(SupplierContract.company_id == company.id, SupplierContract.end_day >= ctx.day)
    ):
        contract.end_day = ctx.day - 1
    for deal in ctx.session.scalars(
        select(Partnership).where(
            (Partnership.company_a_id == company.id) | (Partnership.company_b_id == company.id), Partnership.end_day >= ctx.day
        )
    ):
        deal.end_day = ctx.day - 1
    for offer in ctx.session.scalars(
        select(Proposal).where(
            (Proposal.from_company_id == company.id) | (Proposal.to_company_id == company.id), Proposal.status == "pending"
        )
    ):
        offer.status, offer.resolved_day = "expired", ctx.day
    ctx.session.flush()
    ctx.__dict__.pop("contracts", None)
    ctx.__dict__.pop("partnerships", None)


__all__ = [
    "distribute_to_shareholders", "end_agreements", "holders", "propose_acquisition", "propose_investment",
    "propose_partnership", "respond_proposal", "write_off_stakes",
]
