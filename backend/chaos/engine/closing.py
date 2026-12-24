"""Steps 12 and 13: the evening close. Payroll, rent, overheads, interest, tax, and the flows that keep money circulating."""

from decimal import Decimal

from sqlalchemy import func, select

from ..ledger.service import Line
from ..models import Company, CompanyFinance, Customer, Transaction
from ..money import ZERO, allocate, money
from . import credit, insolvency, labour
from .context import Context
from .production import discard_perishables

BASE_OVERHEAD = Decimal("14.00")
OVERHEAD_PER_HEAD = Decimal("3.00")
STOCK_HOLDING_RATE = Decimal("0.003")
TAX_PERIOD = 7


def daily_overhead(ctx: Context, company: Company) -> Decimal:
    """Insurance, utilities and administration, plus the cost of holding stock."""
    stock = ctx.ledger.balance(company.entity_id, "inventory")
    base = (BASE_OVERHEAD + OVERHEAD_PER_HEAD * len(ctx.staff[company.id])) * Decimal(str(ctx.world.price_level))
    return money(base + stock * STOCK_HOLDING_RATE)


def daily_rent(ctx: Context, company: Company) -> Decimal:
    return sum((p.daily_rent for p in ctx.leases[company.id]), ZERO)


def daily_payroll(ctx: Context, company: Company) -> Decimal:
    return sum((e.salary for e in ctx.staff[company.id]), ZERO)


def close_operating_costs(ctx: Context) -> None:
    """Step 12."""
    discard_perishables(ctx)
    before = {c.entity_id: ctx.ledger.balance(c.entity_id, "income") for c in _customers(ctx)}
    for company in ctx.live_companies:
        settle_arrears(ctx, company)
        _pay_staff(ctx, company)
        _pay_or_owe(ctx, company, daily_rent(ctx, company), "rent", "rent", "Rent")
        _pay_or_owe(ctx, company, daily_overhead(ctx, company), "operations", "overheads", "Overheads")
    _collect_incumbent_sales_tax(ctx)
    labour.run_incumbent_labour_market(ctx)
    _circulate(ctx)
    for c in _customers(ctx):
        earned = float(before[c.entity_id] - ctx.ledger.balance(c.entity_id, "income"))
        c.income = round(0.95 * c.income + 0.05 * earned, 2)


def close_interest_and_tax(ctx: Context) -> None:
    """Step 13, followed by the solvency check that decides each company's status."""
    for company in ctx.live_companies:
        credit.service_loans(ctx, company)
        if ctx.day % TAX_PERIOD == 0:
            _settle_taxes(ctx, company)
        goodwill = money(ctx.ledger.balance(company.entity_id, "goodwill") * Decimal("0.01"))
        if goodwill > 0:
            ctx.ledger.post("amortisation", f"Goodwill, {company.name}",
                            [Line(company.entity_id, "losses", goodwill), Line(company.entity_id, "goodwill", -goodwill)])
        insolvency.assess(ctx, company)


def _customers(ctx: Context) -> list[Customer]:
    if "_customer_rows" not in ctx.__dict__:
        ctx.__dict__["_customer_rows"] = list(
            ctx.session.scalars(select(Customer).where(Customer.world_id == ctx.world.id).order_by(Customer.id))
        )
    return ctx.__dict__["_customer_rows"]


def settle_arrears(ctx: Context, company: Company) -> None:
    """Old debts are paid before new bills: wages first, then the state, then suppliers of services."""
    for person in ctx.staff[company.id]:
        labour.settle_unpaid_wages(ctx, company, person)
    for code, payee, credit_to in (
        ("tax_overdue", ctx.government, "tax_income"), ("accounts_payable", ctx.general, "income"),
    ):
        amount = min(ctx.ledger.owed(company.entity_id, code), ctx.cash(company))
        ctx.pay(company.entity_id, payee, amount, code, credit_to, "arrears", f"Arrears of {company.name}")


def _pay_staff(ctx: Context, company: Company) -> None:
    cash = ctx.cash(company)
    paid, unpaid = [], []
    for person in ctx.staff[company.id]:
        if person.salary <= 0:
            continue
        if cash >= person.salary:
            cash -= person.salary
            paid.append((person, person.salary))
        else:
            unpaid.append(person)
    labour.pay_wages(ctx, company.entity_id, paid)
    owed = sum((p.salary for p in unpaid), ZERO)
    if owed:
        ctx.ledger.post("wages_owed", f"Unpaid wages at {company.name}",
                        [Line(company.entity_id, "wages", owed), Line(company.entity_id, "wages_payable", -owed)])
        for person in unpaid:
            person.unpaid_wages += person.salary


def _pay_or_owe(ctx: Context, company: Company, amount: Decimal, expense: str, kind: str, label: str) -> None:
    if amount <= 0:
        return
    if ctx.cash(company) >= amount:
        ctx.pay(company.entity_id, ctx.general, amount, expense, "revenue", kind, f"{label} for {company.name}")
    else:
        ctx.ledger.post(f"{kind}_owed", f"{label} unpaid by {company.name}",
                        [Line(company.entity_id, expense, amount), Line(company.entity_id, "accounts_payable", -amount)])


def _settle_taxes(ctx: Context, company: Company) -> None:
    """Weekly: remit collected sales tax, then corporate tax on the last seven closed days' profit after loss relief."""
    due = ctx.ledger.owed(company.entity_id, "tax_payable")
    if due > 0:
        paid = min(due, ctx.cash(company))
        ctx.pay(company.entity_id, ctx.government, paid, "tax_payable", "tax_income", "sales_tax", f"Sales tax from {company.name}")
        if due > paid:
            ctx.ledger.post("tax_overdue", f"Sales tax overdue at {company.name}",
                            [Line(company.entity_id, "tax_payable", due - paid), Line(company.entity_id, "tax_overdue", paid - due)])
    profit = ctx.session.scalar(
        select(func.coalesce(func.sum(CompanyFinance.net_profit + CompanyFinance.taxes), 0)).where(
            CompanyFinance.company_id == company.id, CompanyFinance.day >= ctx.day - TAX_PERIOD, CompanyFinance.day < ctx.day
        )
    )
    taxable = Decimal(profit or 0) - company.tax_loss_carryforward
    company.tax_loss_carryforward = money(max(ZERO, -taxable))
    tax = money(max(ZERO, taxable) * ctx.world.corporate_tax_rate)
    if tax <= 0:
        return
    if ctx.cash(company) >= tax:
        ctx.pay(company.entity_id, ctx.government, tax, "taxes", "tax_income", "corporate_tax", f"Corporate tax from {company.name}")
    else:
        ctx.ledger.post("tax_overdue", f"Corporate tax overdue at {company.name}",
                        [Line(company.entity_id, "taxes", tax), Line(company.entity_id, "tax_overdue", -tax)])


def _collect_incumbent_sales_tax(ctx: Context) -> None:
    sales = ctx.session.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.world_id == ctx.world.id, Transaction.day == ctx.day, Transaction.kind == "incumbent_purchase"
        )
    )
    rate = ctx.world.sales_tax_rate
    tax = min(money(Decimal(sales or 0) * rate / (1 + rate)), ctx.ledger.cash(ctx.general))
    ctx.pay(ctx.general, ctx.government, tax, "taxes", "tax_income", "sales_tax", "Sales tax from incumbents")


def _circulate(ctx: Context) -> None:
    """Money that institutions do not need goes back to the people, so the economy cannot seize up (docs/ECONOMY_RULES.md)."""
    ledger = ctx.ledger
    for supplier in ctx.suppliers:
        surplus = ledger.cash(supplier.entity_id) - ledger.owed(supplier.entity_id, "capital")
        ctx.pay(supplier.entity_id, ctx.general, max(ZERO, surplus), "operations", "revenue", "supplier_costs",
                f"Labour and freight of {supplier.name}")
    for company in ctx.companies.values():
        spare = money(ledger.cash(company.founder_entity_id) * Decimal("0.05"))
        ctx.pay(company.founder_entity_id, ctx.general, spare, "consumption", "revenue", "founder_spending", "Founder's household")
    surplus = ledger.cash(ctx.bank) + ledger.balance(ctx.bank, "loans_receivable") - ledger.owed(ctx.bank, "capital")
    ctx.pay(ctx.bank, ctx.government, min(max(ZERO, surplus), ledger.cash(ctx.bank)), "transfers", "income", "bank_surplus",
            "Bank of Novara surplus")
    customers = _customers(ctx)
    weights = [Decimal(str(max(c.income, 1.0))) for c in customers]
    if ctx.day % 7 == 3:
        excess = ledger.cash(ctx.general) - ledger.owed(ctx.general, "capital")
        if excess > 100:
            ctx.distribute(ctx.general, zip([c.entity_id for c in customers], allocate(excess, weights), strict=True),
                           "dividends_paid", "income", "incumbent_dividend", "Incumbent profits paid to households")
    if ctx.day % 7 == 6:
        excess = ledger.cash(ctx.government) - ledger.owed(ctx.government, "capital")
        if excess > 100:
            equal = [Decimal(1)] * len(customers)
            ctx.distribute(ctx.government, zip([c.entity_id for c in customers], allocate(excess, equal), strict=True),
                           "transfers", "income", "citizen_dividend", "Citizen dividend")


__all__ = ["close_interest_and_tax", "close_operating_costs", "daily_overhead", "daily_payroll", "daily_rent"]
