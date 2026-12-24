"""Employment: hiring, dismissal and pay. People move between the twelve companies, incumbents and unemployment."""

from decimal import Decimal

from sqlalchemy import select

from ..models import Company, Employee
from ..money import ZERO, money
from .context import Context

HIRING_FEE = Decimal("40.00")
POACHING_PREMIUM = Decimal("1.12")
INCOME_TAX_RATE = Decimal("0.12")
UNEMPLOYMENT_BENEFIT = Decimal("38.00")


def candidates(ctx: Context, company: Company, salary: Decimal) -> list[Employee]:
    """People in the company's regions who would accept this salary, most skilled first."""
    regions = ctx.company_regions[company.id]
    pool = ctx.session.scalars(
        select(Employee).where(
            Employee.world_id == ctx.world.id,
            Employee.region_id.in_(regions),
            Employee.salary_expectation <= salary,
            (Employee.status == "unemployed")
            | ((Employee.employer == "general") & (Employee.salary * POACHING_PREMIUM <= salary)),
        )
    )
    return sorted(pool, key=lambda e: (-e.skill, e.id))


def employ(ctx: Context, company: Company, person: Employee, role: str, salary: Decimal) -> None:
    person.status, person.employer, person.company_id = "employed", "company", company.id
    person.role, person.salary, person.hired_day = role, salary, ctx.day
    ctx.staff[company.id].append(person)


def release(ctx: Context, person: Employee) -> None:
    if person.company_id is not None:
        ctx.staff[person.company_id].remove(person)
    person.status, person.employer, person.company_id = "unemployed", None, None
    person.role, person.salary, person.hired_day = None, ZERO, None


def settle_unpaid_wages(ctx: Context, company: Company, person: Employee) -> bool:
    """Pay everything owed to one person. False if the company cannot."""
    owed = person.unpaid_wages
    if owed <= 0:
        return True
    if ctx.cash(company) < owed:
        return False
    _pay_person(ctx, company.entity_id, person, owed, "wages_payable")
    person.unpaid_wages = ZERO
    return True


def _pay_person(ctx: Context, employer: int, person: Employee, amount: Decimal, debit: str) -> None:
    pay_wages(ctx, employer, [(person, amount)], debit)


def pay_wages(ctx: Context, employer: int, wages: list[tuple[Employee, Decimal]], debit: str = "wages") -> Decimal:
    """Pay wages in one entry, withholding income tax for the government. Returns the total cost."""
    from ..ledger.service import Line, Movement

    households = ctx.households
    lines, movements, total, withheld = [], [], ZERO, ZERO
    for person, gross in wages:
        if gross <= 0:
            continue
        tax = money(gross * INCOME_TAX_RATE)
        household = households[person.customer_id]
        net = gross - tax
        total += gross
        withheld += tax
        if net > 0:
            lines += [Line(household, "cash", net), Line(household, "income", -net)]
            movements.append(Movement(employer, household, net, "wages"))
    if total <= 0:
        return ZERO
    lines += [Line(employer, debit, total), Line(employer, "cash", -total)]
    if withheld > 0 and employer != ctx.government:
        lines += [Line(ctx.government, "cash", withheld), Line(ctx.government, "tax_income", -withheld)]
        movements.append(Movement(employer, ctx.government, withheld, "income_tax"))
    elif withheld > 0:  # the state withholds from itself: only the net amount is a cost
        lines[-2:] = [Line(employer, debit, total - withheld), Line(employer, "cash", withheld - total)]
    ctx.ledger.post("wages", f"Wages for {len(movements)} people", lines, movements)
    return total


def run_incumbent_labour_market(ctx: Context) -> None:
    """Incumbents pay their staff, then hire or let people go depending on how much cash they hold."""
    staff = list(
        ctx.session.scalars(
            select(Employee).where(Employee.world_id == ctx.world.id, Employee.company_id.is_(None)).order_by(Employee.id)
        )
    )
    for employer, entity in (("general", ctx.general), ("government", ctx.government)):
        people = [e for e in staff if e.employer == employer]
        payroll = sum((e.salary for e in people), ZERO)
        if not payroll:
            continue
        cash = ctx.ledger.cash(entity)
        scale = min(Decimal(1), cash * Decimal("0.5") / payroll)
        pay_wages(ctx, entity, [(e, e.salary if scale == 1 else money(e.salary * scale)) for e in people])
    benefits = [
        (ctx.households[e.customer_id], money(UNEMPLOYMENT_BENEFIT * Decimal(str(ctx.world.price_level))))
        for e in staff
        if e.status == "unemployed"
    ]
    if sum((a for _, a in benefits), ZERO) <= ctx.ledger.cash(ctx.government):
        ctx.distribute(ctx.government, benefits, "transfers", "income", "benefits", "Unemployment benefits")

    rng = ctx.rng("incumbent-labour")
    people = [e for e in staff if e.employer == "general"]
    idle = [e for e in staff if e.status == "unemployed"]
    payroll = sum((e.salary for e in people), ZERO)
    cash = ctx.ledger.cash(ctx.general)
    for person in people:  # ordinary turnover, faster when incumbents are short of money
        if rng.random() < (0.018 if cash < payroll * 5 else 0.004):
            release(ctx, person)
    # Matching people to jobs gets harder as fewer are looking, which leaves some unemployment even in good times.
    workforce = ctx.workforce
    rate = len(idle) / workforce
    if idle and cash > payroll * 5:
        openings = min(len(idle), round(workforce * 0.010 * min(1.5, rate / 0.075) ** 2))
        for person in rng.sample(idle, openings):
            person.status, person.employer, person.role = "employed", "general", "staff"
            person.salary, person.hired_day = money(person.salary_expectation * Decimal("1.05")), ctx.day
