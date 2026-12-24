"""Economic rules, one at a time."""

import json
from collections import Counter
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from chaos.engine import (
    closing,
    credit,
    economy,
    insolvency,
    labour,
    production,
    reports,
    shopping,
    statements,
)
from chaos.engine.context import take_from_stock
from chaos.ledger.archive import archive_lines
from chaos.ledger.service import reconcile
from chaos.models import (
    Company,
    Customer,
    Employee,
    Event,
    Inventory,
    Investment,
    JournalLine,
    Property,
    Proposal,
    Shareholder,
    Transaction,
)
from chaos.money import ZERO, allocate, money


def shop_all_day(bench):
    for hour in range(8, 22):
        shopping.process_purchases(bench.at(bench.ctx.day, hour))
    bench.ctx.flush()
    bench.session.flush()


def stock_up(bench, company, product, units):
    product.production_target = units
    production.run_production(bench.ctx)


# Actions


def test_founding_costs_only_the_letting_fee_and_opens_the_home_region(bench, books_balance):
    company = bench.found()
    lease = bench.ctx.leases[company.id][0]
    assert bench.ctx.cash(company) == Decimal(10_000) - 3 * lease.daily_rent
    assert {bench.ctx.regions[r].key for r in bench.ctx.company_regions[company.id]} == {"solhaven"}
    books_balance()


def test_a_company_name_can_be_used_once(bench):
    bench.found(0)
    row = bench.act(bench.company(1), {"type": "establish_company", "name": "TESTING CO 0", "mission": "", "home_region": "meridia", "focus_market": "food"})[0]
    assert row.status == "rejected"
    assert not bench.company(1).established


def test_refused_action_changes_nothing(bench, books_balance):
    """Expansion pays a letting fee before the opening fee; if the second fails the first must be undone."""
    company = bench.found()
    spare = bench.ctx.cash(company) - Decimal("1001")
    bench.ctx.pay(company.entity_id, bench.ctx.general, spare, "operations", "revenue", "test", "spend")
    before = bench.ctx.ledger.balances(company.entity_id)
    for place in bench.session.scalars(select(Property).where(Property.kind == "outlet")):
        place.daily_rent = Decimal(300)
    row = bench.act(company, {"type": "expand_region", "region": "kessler"})[0]
    assert row.status == "failed"
    assert bench.ctx.ledger.balances(company.entity_id) == before
    assert len(bench.ctx.leases[company.id]) == 1
    books_balance()


def test_unexpected_error_fails_one_action_only(bench, monkeypatch, books_balance):
    from chaos.engine import actions

    company = bench.found()

    def explode(ctx, company, act):
        ctx.pay(company.entity_id, ctx.general, Decimal(500), "marketing", "revenue", "marketing", "half done")
        raise RuntimeError("boom")

    monkeypatch.setitem(actions.HANDLERS, "launch_marketing", explode)
    cash = bench.ctx.cash(company)
    rows = bench.act(company, {"type": "launch_marketing", "amount": "500"}, {"type": "set_strategy", "strategy": "carry on"})
    assert [r.status for r in rows] == ["failed", "executed"]
    assert "boom" not in rows[0].detail
    assert bench.ctx.cash(company) == cash
    assert company.strategy == "carry on"
    books_balance()


def test_companies_cannot_touch_what_is_not_theirs(bench):
    mine, other = bench.found(0), bench.found(1)
    product = bench.product(other)
    rows = bench.act(mine, {"type": "set_price", "product_id": product.id, "price": "10"},
                     {"type": "discontinue_product", "product_id": product.id},
                     {"type": "end_lease", "property_id": bench.ctx.leases[other.id][0].id})
    assert {r.status for r in rows} == {"rejected"}
    assert product.status == "active"


def test_at_most_eight_actions_a_day(bench):
    company = bench.found()
    rows = bench.act(company, *[{"type": "launch_marketing", "amount": "1"}] * 10)
    assert Counter(r.status for r in rows) == {"executed": 8, "rejected": 2}


def test_absurd_prices_are_refused(bench):
    company = bench.found()
    product = bench.product(company)
    rows = bench.act(company, {"type": "set_price", "product_id": product.id, "price": "0.50"},
                     {"type": "set_price", "product_id": product.id, "price": "5000"})
    assert {r.status for r in rows} == {"rejected"}


def test_best_paying_employer_hires_first(bench):
    first, second = bench.found(0), bench.found(1)
    from chaos.engine import actions
    from chaos.engine.actions import Order

    class Row:
        position = 0

    def order(company, salary):
        class Act:
            type, daily_salary = "hire", Decimal(salary)
        return Order(company, Row(), Act(), ())

    ranked = actions.resolve_order(bench.ctx, [order(first, 60), order(second, 90)])
    assert [o.company for o in ranked] == [second, first]


# Production and stock


def test_production_uses_materials_and_labour(bench, books_balance):
    company = bench.found()
    product = bench.product(company, units=1000)
    production.run_production(bench.ctx)
    made = bench.ctx.stock(company.id, product_id=product.id)
    hours = made.quantity * production.unit_labour(bench.ctx.markets[product.market_id], product)
    assert 0 < hours <= production.labour_hours(bench.ctx, company) + 1
    assert made.total_cost == bench.ctx.ledger.balance(company.entity_id, "inventory")
    bench.ctx.flush()
    grain = bench.session.scalar(select(func.sum(Transaction.amount)).where(Transaction.kind == "materials"))
    assert grain == made.total_cost  # bought exactly what it used
    books_balance()


def test_no_cash_no_materials_no_production(bench):
    company = bench.found()
    product = bench.product(company)
    bench.ctx.pay(company.entity_id, bench.ctx.general, bench.ctx.cash(company), "operations", "revenue", "test", "spend all")
    production.run_production(bench.ctx)
    assert product.produced_today == 0


def test_stock_costs_never_leak():
    row = Inventory(company_id=1, quantity=3, total_cost=Decimal("10.00"))
    taken = [take_from_stock(row, 1) for _ in range(3)]
    assert sum(taken) == Decimal("10.00")
    assert (row.quantity, row.total_cost) == (0, ZERO)
    with pytest.raises(ValueError):
        take_from_stock(row, 1)


def test_services_cannot_be_stored(bench, books_balance):
    company = bench.found(market="software")
    product = bench.product(company, market="software", price="25", units=5)
    production.run_production(bench.ctx)
    assert bench.ctx.stock(company.id, product_id=product.id).quantity > 0
    production.discard_perishables(bench.ctx)
    assert bench.ctx.stock(company.id, product_id=product.id).quantity == 0
    books_balance()


# Shopping


def test_sales_move_real_money_and_stock(bench, books_balance):
    company = bench.found()
    product = bench.product(company, price="8", units=60)
    company.awareness = 100
    production.run_production(bench.ctx)
    made = bench.ctx.stock(company.id, product_id=product.id).quantity
    before = bench.ctx.cash(company)
    shop_all_day(bench)
    sales = bench.session.execute(
        select(func.sum(Transaction.amount), func.sum(Transaction.quantity)).where(Transaction.kind == "sale")
    ).one()
    assert sales[1] == product.units_sold > 0
    assert sales[0] == product.units_sold * Decimal("8.00")
    assert bench.ctx.cash(company) - before == sales[0]
    assert bench.ctx.stock(company.id, product_id=product.id).quantity == made - product.units_sold >= 0
    rate = bench.world.sales_tax_rate
    assert abs(bench.ctx.ledger.owed(company.entity_id, "tax_payable") - sales[0] * rate / (1 + rate)) < Decimal("0.20")
    books_balance()


def test_nothing_is_sold_without_stock(bench):
    company = bench.found()
    product = bench.product(company, price="5", units=0)
    company.awareness = 100
    shop_all_day(bench)
    assert product.units_sold == 0
    assert product.unmet_demand > 0


def test_products_sell_only_where_the_company_is_open(bench):
    company = bench.found(region="kessler")
    bench.product(company, price="8", units=60)
    company.awareness = 100
    production.run_production(bench.ctx)
    shop_all_day(bench)
    regions = set(bench.session.scalars(select(Transaction.region_id).where(Transaction.kind == "sale")))
    assert regions == {bench.ctx.region_by_key["kessler"].id}


def test_price_quality_and_reputation_matter(bench):
    company = bench.found()
    product = bench.product(company)
    customer = bench.session.scalar(select(Customer).limit(1))
    market = bench.ctx.markets[product.market_id]

    def score():
        return shopping.appeal(product, company, market, customer, 1.0)

    base = score()
    product.price = Decimal(9)
    assert score() > base
    product.price = Decimal(12)
    product.quality += 15
    assert score() > base
    product.quality -= 15
    company.reputation += 20
    assert score() > base


# People


def test_payroll_reaches_households_and_the_state(bench, books_balance):
    company = bench.found()
    rows = bench.act(company, {"type": "hire", "role": "production", "count": 2, "daily_salary": "150"})
    assert rows[0].status == "executed"
    staff = bench.ctx.staff[company.id]
    before = {e.id: bench.ctx.ledger.cash(bench.ctx.households[e.customer_id]) for e in staff}
    cash = bench.ctx.cash(company)
    labour.pay_wages(bench.ctx, company.entity_id, [(e, e.salary) for e in staff])
    assert cash - bench.ctx.cash(company) == Decimal(300)
    for e in staff:
        assert bench.ctx.ledger.cash(bench.ctx.households[e.customer_id]) - before[e.id] == Decimal(132)
    books_balance()


def test_premises_limit_headcount(bench):
    company = bench.found()
    bench.act(company, {"type": "hire", "role": "production", "count": 25, "daily_salary": "200"})
    assert len(bench.ctx.staff[company.id]) == bench.ctx.headcount_capacity(company.id) < 25
    assert bench.act(company, {"type": "hire", "role": "sales", "count": 1, "daily_salary": "200"})[0].status == "failed"


def test_nobody_works_for_two_employers(bench):
    for i in range(3):
        bench.act(bench.found(i), {"type": "hire", "role": "production", "count": 5, "daily_salary": "160"})
    bench.session.flush()
    people = [e.id for team in bench.ctx.staff.values() for e in team]
    assert len(people) == len(set(people))
    assert bench.session.scalar(select(func.count()).where(Employee.company_id.is_not(None))) == len(people)


# Credit


def test_loan_is_limited_by_the_bank_and_repaid_with_interest(bench, books_balance):
    company = bench.found()
    limit = credit.credit_limit(bench.ctx, company)
    row = bench.act(company, {"type": "take_loan", "amount": "1000000", "term_days": 10})[0]
    assert row.status == "executed"
    loan = credit.loans_of(bench.ctx, company)[0]
    assert loan.outstanding == limit
    for day in range(2, 12):
        bench.at(day, 22)
        credit.service_loans(bench.ctx, company)
    assert loan.status == "repaid"
    assert bench.ctx.ledger.balance(company.entity_id, "interest") > 0
    assert bench.ctx.ledger.balance(bench.ctx.bank, "loans_receivable") == 0
    books_balance()


# Deals


def test_investment_needs_consent_and_issues_shares(bench, books_balance):
    investor, target = bench.found(0), bench.found(1)
    bench.act(investor, {"type": "propose_investment", "company_id": target.id, "amount": "2000"})
    offer = bench.session.scalar(select(Proposal))
    assert target.shares_outstanding == 10_000
    assert bench.act(investor, {"type": "respond_proposal", "proposal_id": offer.id, "accept": True})[0].status == "rejected"
    cash = bench.ctx.cash(target)
    assert bench.act(target, {"type": "respond_proposal", "proposal_id": offer.id, "accept": True})[0].status == "executed"
    assert bench.ctx.cash(target) == cash + 2000
    held = bench.session.scalar(select(Shareholder.shares).where(Shareholder.company_id == target.id, Shareholder.holder_entity_id == investor.entity_id))
    assert held == 2000 and target.shares_outstanding == 12_000
    books_balance()


def test_acquisition_moves_everything_and_pays_the_founder(bench, books_balance):
    buyer, target = bench.found(0), bench.found(1)
    product = bench.product(target)
    bench.act(target, {"type": "hire", "role": "production", "count": 2, "daily_salary": "150"},
              {"type": "take_loan", "amount": "1000", "term_days": 30})
    production.run_production(bench.ctx)
    bench.act(buyer, {"type": "propose_acquisition", "company_id": target.id, "amount": "9000"})
    offer = bench.session.scalar(select(Proposal))
    assert bench.act(target, {"type": "respond_proposal", "proposal_id": offer.id, "accept": True})[0].status == "executed"
    assert (target.status, target.acquired_by_company_id) == ("acquired", buyer.id)
    assert bench.ctx.ledger.cash(target.founder_entity_id) == Decimal(9000)
    assert product.company_id == buyer.id and len(bench.ctx.staff[buyer.id]) == 2
    assert credit.loans_of(bench.ctx, buyer)[0].outstanding == Decimal(1000)
    assert all(v == 0 for c, v in bench.ctx.ledger.balances(target.entity_id).items() if c in ("cash", "inventory", "loans_payable"))
    assert not bench.ctx.products_of(target.id)
    books_balance()


# Insolvency


def test_the_books_decide_bankruptcy(bench, books_balance):
    company, investor = bench.found(0), bench.found(1)
    bench.act(investor, {"type": "propose_investment", "company_id": company.id, "amount": "1000"})
    bench.act(company, {"type": "respond_proposal", "proposal_id": bench.session.scalar(select(Proposal.id)), "accept": True})
    bench.product(company)
    bench.act(company, {"type": "hire", "role": "production", "count": 3, "daily_salary": "150"},
              {"type": "take_loan", "amount": "3000", "term_days": 60})
    bench.ctx.pay(company.entity_id, bench.ctx.general, bench.ctx.cash(company), "operations", "revenue", "test", "waste everything")
    states = []
    for day in range(2, 10):
        ctx = bench.at(day, 22)
        closing.close_operating_costs(ctx)
        closing.close_interest_and_tax(ctx)
        states.append(company.status)
        books_balance()
    assert states[0] == "distressed" and states[-1] == "bankrupt"
    assert not bench.ctx.staff[company.id] and not bench.ctx.products_of(company.id)
    assert all(v == 0 for c, v in bench.ctx.ledger.balances(company.entity_id).items() if c in ("cash", "inventory", "wages_payable", "loans_payable", "accounts_payable"))
    assert bench.session.scalar(select(Investment.book_value)) == 0
    assert bench.session.scalar(select(func.count()).where(Event.kind == "bankruptcy")) == 1
    assert bench.ctx.ledger.money_supply() == bench.world.money_supply


def test_a_company_can_recover(bench):
    company = bench.found()
    bench.ctx.pay(company.entity_id, bench.ctx.general, bench.ctx.cash(company), "operations", "revenue", "test", "waste")
    closing.close_operating_costs(bench.at(2, 22))
    insolvency.assess(bench.ctx, company)
    assert company.status == "distressed"
    bench.grant(company, "5000")
    closing.close_operating_costs(bench.at(3, 22))
    insolvency.assess(bench.ctx, company)
    assert (company.status, company.days_in_arrears) == ("active", 0)


# World


@pytest.mark.parametrize("kind", [k for k, _, _ in economy.EVENT_KINDS])
def test_every_world_event_can_happen_and_has_an_effect(bench, kind):
    ctx = bench.at(5, 0)
    build = next(b for k, _, b in economy.EVENT_KINDS if k == kind)

    def fingerprint():
        w = ctx.world
        return (
            [(m.budget_weight, m.labour_hours) for m in ctx.markets.values()], w.sales_tax_rate, w.corporate_tax_rate, w.base_interest_rate,
        )

    before = fingerprint()
    build(ctx, ctx.rng("test", kind))
    event = bench.session.scalar(select(Event).where(Event.category == "world", Event.kind != "genesis"))
    assert event is not None and event.major
    assert fingerprint() != before or event.data["effects"]


def test_archiving_keeps_every_balance_provable(bench, books_balance):
    company = bench.found()
    for day in (2, 40, 80):
        bench.at(day, 22)
        bench.ctx.pay(company.entity_id, bench.ctx.general, Decimal(10), "marketing", "revenue", "test", "spend")
    books_balance()
    lines = bench.session.scalar(select(func.count()).select_from(JournalLine))
    moved = archive_lines(bench.session, bench.world.id, keep_days=30)
    assert 0 < moved < lines
    assert archive_lines(bench.session, bench.world.id, keep_days=30) == 0
    assert reconcile(bench.session, bench.world.id) == []


def test_statement_matches_the_ledger(bench):
    company = bench.found()
    product = bench.product(company, price="8", units=60)
    company.awareness = 100
    stock_up(bench, company, product, 60)
    shop_all_day(bench)
    closing.close_operating_costs(bench.at(1, 22))
    closing.close_interest_and_tax(bench.ctx)
    ctx = bench.at(1, 23)
    statements.close_markets(ctx)
    row = statements.close_finances(ctx)[company.id]
    assert row.revenue > 0
    assert row.equity == ctx.ledger.equity(company.entity_id) == row.total_assets - row.total_liabilities
    assert row.equity - Decimal(10_000) == row.net_profit  # day one: everything that changed went through the P&L


def test_a_young_company_is_not_worthless(bench):
    company = bench.found()
    bench.product(company)
    ctx = bench.at(1, 23)
    statements.close_markets(ctx)
    row = statements.close_finances(ctx)[company.id]
    assert row.equity / 2 < row.valuation <= row.equity
    investor = bench.found(1)
    bench.act(investor, {"type": "propose_investment", "company_id": company.id, "amount": "900"})
    company.valuation = Decimal(0)
    bench.act(company, {"type": "respond_proposal", "proposal_id": bench.session.scalar(select(Proposal.id)), "accept": True})
    stake = bench.session.scalar(select(Shareholder.shares).where(Shareholder.holder_entity_id == investor.entity_id, Shareholder.company_id == company.id))
    assert stake / company.shares_outstanding < 0.11


def test_allocate_is_exact():
    for total in ("0.01", "100.00", "33.33"):
        parts = allocate(money(total), [Decimal(1), Decimal(1), Decimal(1)])
        assert sum(parts) == money(total)


def test_reports_reveal_nothing_private_about_rivals(bench):
    """Give one company unmistakable private figures and look for them in everybody else's report."""
    secretive, others = bench.found(0), [bench.found(1), bench.found(2)]
    bench.product(secretive)
    bench.act(secretive, {"type": "set_strategy", "strategy": "SECRET-PLAN", "goals": ["SECRET-GOAL"]},
              {"type": "take_loan", "amount": "1234.56", "term_days": 30},
              {"type": "propose_investment", "company_id": others[0].id, "amount": "777.77", "message": "SECRET-OFFER"})
    production.run_production(bench.ctx)
    private = ["SECRET-PLAN", "SECRET-GOAL", str(bench.ctx.cash(secretive)), "1234.56"]
    public = reports.public_information(bench.ctx)
    own = json.dumps(reports.build_report(bench.ctx, secretive, public), default=str)
    assert all(secret in own for secret in private[:3])
    for rival in others:
        text = json.dumps(reports.build_report(bench.ctx, rival, public), default=str)
        assert [s for s in private if s in text] == []
    assert "SECRET-OFFER" not in text and "777.77" not in text  # the offer was made to the other rival


def test_companies_are_separate(bench):
    assert len({c.entity_id for c in bench.session.scalars(select(Company))}) == 12
