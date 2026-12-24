"""Company status is decided here, by the books. No agent can declare itself bankrupt or healthy."""

from decimal import Decimal

from ..ledger.service import Line
from ..models import Company
from ..money import ZERO, allocate, money
from . import credit, deals, labour
from .context import Context

ARREARS_LIMIT = 6  # consecutive closes with unpaid obligations before the court steps in


def in_arrears(ctx: Context, company: Company) -> bool:
    owed = sum(
        (ctx.ledger.owed(company.entity_id, code) for code in ("wages_payable", "accounts_payable", "tax_overdue")), ZERO
    )
    return owed > 0 or any(loan.missed_payments > 0 for loan in credit.loans_of(ctx, company))


def assess(ctx: Context, company: Company) -> None:
    if in_arrears(ctx, company):
        company.days_in_arrears += 1
        if company.status == "active":
            company.status = "distressed"
            ctx.event("distress", "finance", f"{company.name} misses payments",
                      "The company cannot meet today's obligations. Creditors allow a few days to recover.", major=True, company=company)
    elif company.status == "distressed":
        company.status, company.days_in_arrears = "active", 0
        ctx.event("recovery", "finance", f"{company.name} is back on its feet", "All overdue obligations are paid.",
                  major=True, company=company)
    else:
        company.days_in_arrears = 0
    hopeless = company.days_in_arrears >= 3 and ctx.ledger.equity(company.entity_id) < 0
    if company.days_in_arrears >= ARREARS_LIMIT or hopeless:
        liquidate(ctx, company)


def liquidate(ctx: Context, company: Company) -> None:
    """Sell what can be sold, pay creditors in legal order, write off the rest, and close the company."""
    from .actions import clear_stock

    entity, ledger = company.entity_id, ctx.ledger
    debts = {code: ledger.owed(entity, code) for code in ("wages_payable", "tax_payable", "tax_overdue", "loans_payable", "accounts_payable")}
    for stock in ctx.inventory_of(company.id):
        clear_stock(ctx, company, stock, Decimal("0.4"), f"Liquidation of {company.name}")
    _sell_stakes(ctx, company)

    unpaid = [e for e in ctx.staff[company.id] if e.unpaid_wages > 0]
    owed = sum((e.unpaid_wages for e in unpaid), ZERO)
    if owed:
        pot = min(owed, ctx.cash(company))
        labour.pay_wages(ctx, entity, list(zip(unpaid, allocate(pot, [e.unpaid_wages for e in unpaid]), strict=True)), "wages_payable")
    tax = debts["tax_payable"] + debts["tax_overdue"]
    if tax and ctx.cash(company):
        for code in ("tax_overdue", "tax_payable"):
            ctx.pay(entity, ctx.government, min(debts[code], ctx.cash(company)), code, "tax_income", "liquidation_tax", f"Tax claim on {company.name}")
    bank_loss = ZERO
    for loan in credit.loans_of(ctx, company):
        credit.repay(ctx, company, loan, loan.outstanding)
        if loan.outstanding > 0:
            bank_loss += loan.outstanding
            ledger.post("loan_write_off", f"Loan to {company.name} written off",
                        [Line(entity, "loans_payable", loan.outstanding), Line(entity, "income", -loan.outstanding),
                         Line(ctx.bank, "losses", loan.outstanding), Line(ctx.bank, "loans_receivable", -loan.outstanding)])
            loan.outstanding, loan.status = ZERO, "defaulted"
    ctx.pay(entity, ctx.general, min(ledger.owed(entity, "accounts_payable"), ctx.cash(company)), "accounts_payable", "income",
            "liquidation_trade", f"Trade claims on {company.name}")
    for code in ("wages_payable", "tax_payable", "tax_overdue", "accounts_payable"):
        rest = ledger.owed(entity, code)
        if rest > 0:
            ledger.post("debt_discharged", f"Claims on {company.name} discharged", [Line(entity, code, rest), Line(entity, "income", -rest)])
    goodwill = ledger.balance(entity, "goodwill")
    if goodwill > 0:
        ledger.post("goodwill_written_off", company.name, [Line(entity, "losses", goodwill), Line(entity, "goodwill", -goodwill)])
    if ctx.cash(company) > 0:
        deals.distribute_to_shareholders(ctx, company, ctx.cash(company), "liquidation")
    deals.write_off_stakes(ctx, company)

    staff = list(ctx.staff[company.id])
    for person in staff:
        person.unpaid_wages = ZERO
        labour.release(ctx, person)
    for place in ctx.leases.pop(company.id, []):
        place.tenant_company_id, place.leased_day = None, None
    for product in ctx.products_of(company.id):
        product.status, product.production_target = "discontinued", 0
    deals.end_agreements(ctx, company)
    company.status, company.closed_day, company.valuation = "bankrupt", ctx.day, ZERO
    ctx.agents[company.id].status = "retired"
    total = sum(debts.values(), ZERO)
    ctx.event("bankruptcy", "finance", f"{company.name} goes bankrupt",
              f"The company closes with {total:,.0f} NCR in debts; {len(staff)} people lose their jobs and lenders write off {bank_loss:,.0f} NCR.",
              major=True, company=company, debts=str(total), jobs_lost=len(staff), bank_loss=str(bank_loss))


def _sell_stakes(ctx: Context, company: Company) -> None:
    """Stakes in other companies go to incumbent investors at half their current value."""
    from sqlalchemy import select

    from ..models import Investment, Shareholder

    for row in ctx.session.scalars(
        select(Shareholder).where(Shareholder.holder_entity_id == company.entity_id, Shareholder.shares > 0).order_by(Shareholder.id)
    ).all():
        target = ctx.companies[row.company_id]
        value = money(target.valuation * row.shares / target.shares_outstanding / 2)
        price = min(value, ctx.ledger.cash(ctx.general))
        ctx.pay(ctx.general, company.entity_id, price, "investments", "income", "stake_sale", f"Stake in {target.name}")
        buyer = deals.holding(ctx, target, ctx.general)
        if buyer:
            buyer.shares += row.shares
            row.shares = 0
        else:
            row.holder_entity_id = ctx.general
    for stake in ctx.session.scalars(
        select(Investment).where(Investment.investor_company_id == company.id, Investment.book_value > 0)
    ):
        ctx.ledger.post("stake_closed", "Stake sold in liquidation",
                        [Line(company.entity_id, "losses", stake.book_value), Line(company.entity_id, "investments", -stake.book_value)])
        stake.book_value = ZERO
    ctx.session.flush()
