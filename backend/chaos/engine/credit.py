"""Bank lending. The Bank of Novara lends money it holds and prices risk; it never creates money."""

from decimal import Decimal

from sqlalchemy import func, select

from ..ledger.service import Line, Movement
from ..models import Company, CompanyFinance, Loan
from ..money import ZERO, money
from .context import Context


def average_profit(ctx: Context, company: Company, days: int = 14) -> Decimal:
    """Mean daily profit, one-off gains excluded, over the last `days` closed days (zero before the first close)."""
    value = ctx.session.scalar(
        select(func.avg(CompanyFinance.net_profit - CompanyFinance.other_income)).where(
            CompanyFinance.company_id == company.id, CompanyFinance.day > ctx.day - 1 - days
        )
    )
    return money(value or 0)


def credit_limit(ctx: Context, company: Company) -> Decimal:
    """Additional borrowing the bank would approve now."""
    if company.days_in_arrears or company.status != "active":
        return ZERO
    equity = max(ZERO, ctx.ledger.tangible_equity(company.entity_id))
    profit = average_profit(ctx, company)
    capacity = equity * Decimal("0.6") + max(ZERO, profit) * 20 + min(ZERO, profit) * 10
    debt = ctx.ledger.owed(company.entity_id, "loans_payable")
    ceiling = (ctx.ledger.cash(ctx.bank) + debt) * Decimal("0.15")  # for all loans to one borrower together
    return money(max(ZERO, min(capacity, ceiling) - debt))


def loan_rate(ctx: Context, company: Company) -> Decimal:
    equity = max(Decimal(1), ctx.ledger.tangible_equity(company.entity_id))
    leverage = min(Decimal(2), ctx.ledger.owed(company.entity_id, "loans_payable") / equity)
    risk = Decimal("0.0003") + leverage * Decimal("0.0006") + (Decimal("0.0004") if average_profit(ctx, company) < 0 else ZERO)
    return (ctx.world.base_interest_rate + risk).quantize(Decimal("0.000001"))


def loans_of(ctx: Context, company: Company) -> list[Loan]:
    return list(
        ctx.session.scalars(select(Loan).where(Loan.company_id == company.id, Loan.status == "active").order_by(Loan.id))
    )


def lend(ctx: Context, company: Company, amount: Decimal, term_days: int) -> Loan:
    loan = Loan(
        world_id=ctx.world.id, company_id=company.id, principal=amount, outstanding=amount,
        daily_rate=loan_rate(ctx, company), term_days=term_days, start_day=ctx.day, missed_payments=0,
    )
    ctx.ledger.post(
        "loan", f"Loan to {company.name}",
        [
            Line(company.entity_id, "cash", amount), Line(company.entity_id, "loans_payable", -amount),
            Line(ctx.bank, "loans_receivable", amount), Line(ctx.bank, "cash", -amount),
        ],
        [Movement(ctx.bank, company.entity_id, amount, "loan")],
    )
    ctx.session.add(loan)
    ctx.session.flush()
    return loan


def repay(ctx: Context, company: Company, loan: Loan, amount: Decimal) -> Decimal:
    amount = min(amount, loan.outstanding, ctx.cash(company))
    if amount <= 0:
        return ZERO
    ctx.ledger.post(
        "loan_repayment", f"Repayment by {company.name}",
        [
            Line(company.entity_id, "loans_payable", amount), Line(company.entity_id, "cash", -amount),
            Line(ctx.bank, "cash", amount), Line(ctx.bank, "loans_receivable", -amount),
        ],
        [Movement(company.entity_id, ctx.bank, amount, "loan_repayment")],
    )
    loan.outstanding -= amount
    if loan.outstanding == 0:
        loan.status = "repaid"
    return amount


def service_loans(ctx: Context, company: Company) -> None:
    """Interest and the daily instalment. An instalment that cannot be paid in full counts as missed."""
    for loan in loans_of(ctx, company):
        interest = money(loan.outstanding * loan.daily_rate)
        if interest and ctx.cash(company) >= interest:
            ctx.pay(company.entity_id, ctx.bank, interest, "interest", "interest_income", "interest", f"Interest from {company.name}")
        elif interest:  # unpaid interest is added to the debt
            ctx.ledger.post(
                "interest_capitalised", f"Unpaid interest, {company.name}",
                [
                    Line(company.entity_id, "interest", interest), Line(company.entity_id, "loans_payable", -interest),
                    Line(ctx.bank, "loans_receivable", interest), Line(ctx.bank, "interest_income", -interest),
                ],
            )
            loan.outstanding += interest
        days_left = max(1, loan.start_day + loan.term_days - ctx.day)
        due = money(loan.outstanding / days_left)
        due = max(due, min(loan.outstanding, Decimal("0.01")))
        if ctx.cash(company) >= due:
            repay(ctx, company, loan, due)
            loan.missed_payments = 0
        else:
            loan.missed_payments += 1
