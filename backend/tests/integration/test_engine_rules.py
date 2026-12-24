"""Rules of the game that a clever or careless CEO must not be able to bend."""

from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from chaos.agents.schemas import parse_action
from chaos.db import transaction
from chaos.engine import actions, chronicle, credit, insolvency
from chaos.engine.context import Context
from chaos.ledger.archive import archive_lines
from chaos.ledger.service import Line, Movement, reconcile
from chaos.models import (
    Agent,
    AgentDecision,
    DecisionAction,
    JournalLine,
    JournalLineArchive,
    NewsArticle,
    Proposal,
    SimulationTick,
    World,
)
from chaos.worker import runner

D = Decimal


@pytest.fixture
def ctx(session, world_id):
    """Day 1, hour 6, with ten companies founded: the first three in one region."""
    context = Context(session, session.get_one(World, world_id), 6)
    for number, company in enumerate(context.live_companies[:10]):
        region = ["solhaven", "solhaven", "solhaven", "ironvale", "ironvale", "meridia", "meridia", "northreach", "northreach", "kessler"][number % 10]
        play(context, company, {"type": "establish_company", "name": f"Firm {number}", "mission": "", "home_region": region, "focus_market": "food"})
    return context


def play(ctx, company, raw):
    action, problem = parse_action(raw)
    assert action is not None, problem
    return actions.HANDLERS[action.type](ctx, company, action)


def firms(ctx):
    return list(ctx.companies.values())


def grant(ctx, company, amount):
    """Give a company more money, paid by the incumbents."""
    ctx.pay(ctx.general, company.entity_id, D(amount), "transfers", "income", "test_grant", "Test money")


def settle(ctx):
    ctx.ledger.flush()
    ctx.session.flush()
    assert reconcile(ctx.session, ctx.world.id) == []


def launch(ctx, company, name="Soup", market="food", price="14.00"):
    play(ctx, company, {"type": "create_product", "name": name, "description": "", "market": market, "target_price": price, "units_per_day": 5})
    return ctx.products_of(company.id)[-1]


# Deals


@pytest.mark.parametrize("kind", ["co_marketing", "joint_procurement"])
def test_two_companies_can_become_partners(ctx, kind):
    a, b = firms(ctx)[:2]
    play(ctx, a, {"type": "propose_partnership", "company_id": b.id, "kind": kind})
    offer = ctx.session.scalars(select(Proposal)).one()
    play(ctx, b, {"type": "respond_proposal", "proposal_id": offer.id, "accept": True})
    assert offer.status == "accepted" and len(ctx.partnerships) == 1


def test_nobody_can_answer_an_offer_made_to_someone_else(ctx):
    a, b, c = firms(ctx)[:3]
    grant(ctx, a, 5000)
    play(ctx, a, {"type": "propose_acquisition", "company_id": b.id, "amount": "10"})
    offer = ctx.session.scalars(select(Proposal)).one()
    for outsider in (a, c):
        with pytest.raises(actions.Refused):
            play(ctx, outsider, {"type": "respond_proposal", "proposal_id": offer.id, "accept": True})


def test_an_acquisition_keeps_the_books_and_the_ownership_right(ctx):
    a, b, c = firms(ctx)[:3]
    grant(ctx, a, 30_000)
    product = launch(ctx, b)
    play(ctx, b, {"type": "take_loan", "amount": "2000", "term_days": 30})
    play(ctx, c, {"type": "propose_investment", "company_id": b.id, "amount": "3000"})
    stake = ctx.session.scalars(select(Proposal).where(Proposal.kind == "investment")).one()
    play(ctx, b, {"type": "respond_proposal", "proposal_id": stake.id, "accept": True})
    play(ctx, a, {"type": "propose_acquisition", "company_id": b.id, "amount": "20000"})
    offer = ctx.session.scalars(select(Proposal).where(Proposal.kind == "acquisition")).one()
    before = ctx.cash(c)
    play(ctx, b, {"type": "respond_proposal", "proposal_id": offer.id, "accept": True})
    settle(ctx)
    assert b.status == "acquired" and product.company_id == a.id
    assert ctx.cash(b) == 0 and ctx.ledger.equity(b.entity_id) == 0
    assert ctx.cash(c) > before  # the minority shareholder is paid as well
    assert credit.loans_of(ctx, a)[0].outstanding == D("2000.00")


def test_a_failed_acceptance_changes_nothing(ctx):
    a, b = firms(ctx)[:2]
    play(ctx, a, {"type": "propose_acquisition", "company_id": b.id, "amount": "5000"})
    offer = ctx.session.scalars(select(Proposal)).one()
    ctx.pay(a.entity_id, ctx.general, ctx.cash(a), "marketing", "revenue", "marketing", "Spent it all")
    rows = queue(ctx, b, [{"type": "respond_proposal", "proposal_id": offer.id, "accept": True}])
    actions.carry_out_decisions(ctx)
    ctx.session.refresh(offer)
    assert rows[0].status == "failed" and "no longer fund" in rows[0].detail
    assert ctx.companies[b.id].status == "active" and offer.status != "accepted"
    settle(ctx)


# Money that is not there


def test_companies_cannot_inflate_their_credit_by_investing_in_each_other(ctx):
    a, b = firms(ctx)[:2]
    limit = credit.credit_limit(ctx, a)
    assert limit > 0
    for one, two in ((a, b), (b, a)):
        play(ctx, one, {"type": "propose_investment", "company_id": two.id, "amount": "8000"})
        offer = ctx.session.scalars(select(Proposal).where(Proposal.status == "pending")).one()
        play(ctx, two, {"type": "respond_proposal", "proposal_id": offer.id, "accept": True})
    assert ctx.cash(a) <= D("10000") and ctx.cash(b) <= D("10000")
    assert credit.credit_limit(ctx, a) <= limit


def test_founding_capital_cannot_be_paid_out_through_cross_holdings(ctx):
    a, b = firms(ctx)[:2]
    for one, two in ((a, b), (b, a)):
        play(ctx, one, {"type": "propose_investment", "company_id": two.id, "amount": "8000"})
        offer = ctx.session.scalars(select(Proposal).where(Proposal.status == "pending")).one()
        play(ctx, two, {"type": "respond_proposal", "proposal_id": offer.id, "accept": True})
    with pytest.raises(actions.Refused):
        play(ctx, a, {"type": "pay_dividend", "amount": "5000"})


def test_splitting_a_research_budget_brings_no_advantage(ctx):
    one, many = firms(ctx)[0], firms(ctx)[1]
    ctx.rng = lambda *scope: type("Even", (), {"gauss": lambda *_: 0.0, "uniform": lambda *_: 1.0})()  # same luck for both
    whole, split = launch(ctx, one), launch(ctx, many)
    assert whole.quality == split.quality
    play(ctx, one, {"type": "invest_research", "product_id": whole.id, "amount": "1600"})
    for _ in range(8):
        play(ctx, many, {"type": "invest_research", "product_id": split.id, "amount": "200"})
    assert split.quality <= whole.quality + 0.5


def test_a_volume_promise_has_consequences(ctx):
    """A discount is given for a daily volume. Promising the moon and buying nothing must not keep the discount."""
    company, supplier = firms(ctx)[0], ctx.suppliers[0]
    play(ctx, company, {"type": "negotiate_supplier", "supplier_id": supplier.id, "discount_pct": 5, "daily_volume": 100_000, "term_days": 60})
    settle(ctx)
    ctx.world.current_tick = ctx.tick  # hour 6 has been played by hand
    ctx.session.commit()
    for tick in range(ctx.world.current_tick + 1, 24 * 14):
        assert runner.run_next_tick(ctx.world.id), tick
    ctx.session.expire_all()
    later = Context(ctx.session, ctx.world, 24 * 14)
    promised = [(c.start_day, c.end_day, c.daily_volume) for c in later.contracts if c.company_id == company.id and c.daily_volume == 100_000]
    assert not promised  # the CEO may have signed a new, honest contract since


# Closing down


def test_bankruptcy_pays_in_order_and_leaves_nothing_behind(ctx):
    company = firms(ctx)[0]
    launch(ctx, company)
    play(ctx, company, {"type": "take_loan", "amount": "3000", "term_days": 30})
    play(ctx, company, {"type": "hire", "role": "production", "count": 3, "daily_salary": "200"})
    ctx.pay(company.entity_id, ctx.general, ctx.cash(company) - 100, "marketing", "revenue", "marketing", "Spent it all")
    insolvency.liquidate(ctx, company)
    settle(ctx)
    held = ctx.ledger.balances(company.entity_id)
    left = {c: v for c, v in held.items() if v and c in ("cash", "inventory", "investments", "goodwill", "wages_payable", "tax_payable",
                                                          "tax_overdue", "accounts_payable", "loans_payable")}
    assert left == {} and company.status == "bankrupt" and not ctx.staff[company.id]


# Decisions


def queue(ctx, company, raws):
    agent = ctx.session.scalars(select(Agent).where(Agent.ceo_id == company.ceo_id)).one()
    decision = AgentDecision(
        world_id=ctx.world.id, agent_id=agent.id, company_id=company.id, day=ctx.day, decision_type="test", reasoning_summary="",
        expected_outcome="", risk_assessment="low", provider="test", model="test",
    )
    ctx.session.add(decision)
    ctx.session.flush()
    rows = [DecisionAction(decision_id=decision.id, position=i, type=str(r.get("type")), parameters=r) for i, r in enumerate(raws)]
    ctx.session.add_all(rows)
    ctx.session.flush()
    return rows


def test_one_impossible_action_does_not_spoil_the_others(ctx, monkeypatch):
    company = firms(ctx)[0]
    monkeypatch.setitem(actions.HANDLERS, "set_strategy", lambda *_: 1 / 0)
    rows = queue(ctx, company, [
        {"type": "set_strategy", "strategy": "x"},
        {"type": "respond_proposal", "proposal_id": 2**63 - 1, "accept": True},
        {"type": "declare_bankruptcy"},
        {"type": "launch_marketing", "amount": "100"},
    ])
    before = ctx.cash(company)
    actions.carry_out_decisions(ctx)
    assert [r.status for r in rows] == ["failed", "rejected", "rejected", "executed"]
    assert "ZeroDivision" not in rows[0].detail
    assert ctx.cash(company) == before - 100
    settle(ctx)


def test_a_company_cannot_touch_what_belongs_to_another(ctx):
    owner, thief = firms(ctx)[:2]
    product = launch(ctx, owner)
    play(ctx, owner, {"type": "take_loan", "amount": "500", "term_days": 30})
    loan, lease = credit.loans_of(ctx, owner)[0], ctx.leases[owner.id][0]
    for raw in (
        {"type": "set_price", "product_id": product.id, "price": "10"},
        {"type": "discontinue_product", "product_id": product.id},
        {"type": "invest_research", "product_id": product.id, "amount": "10"},
        {"type": "repay_loan", "loan_id": loan.id, "amount": "10"},
        {"type": "end_lease", "property_id": lease.id},
    ):
        with pytest.raises(actions.Refused):
            play(ctx, thief, raw)


# News, history and retention


def test_milestones_reach_the_paper_the_next_day(ctx):
    session, world, company = ctx.session, ctx.world, firms(ctx)[0]
    evening = Context(session, world, 23)
    evening.event("milestone", "company", "A great milestone", major=True, company=company, key="test")
    session.flush()
    next_evening = Context(session, world, 47)
    chronicle.publish_news(next_evening, {})
    assert "A great milestone" in session.scalars(select(NewsArticle.headline)).all()


def test_archiving_keeps_every_balance_provable(session, world_id):
    ctx = Context(session, session.get_one(World, world_id), 30)
    a, b = firms(ctx)[:2]
    ctx.ledger.post(
        "test", "test",
        [Line(a.entity_id, "marketing", D(5)), Line(a.entity_id, "cash", D(-5)), Line(b.entity_id, "cash", D(5)), Line(b.entity_id, "revenue", D(-5))],
        [Movement(a.entity_id, b.entity_id, D(5), "test")],
    )
    settle(ctx)
    lines = session.scalar(select(func.count()).select_from(JournalLine))
    ctx.world.current_tick = 24 * 100
    moved = archive_lines(session, world_id, 30)
    assert moved == lines == session.scalar(select(func.count()).select_from(JournalLineArchive))
    assert reconcile(session, world_id) == []
    assert archive_lines(session, world_id, 30) == 0
    assert reconcile(session, world_id) == []


# Failures outside the tick itself


def test_a_failure_while_collecting_decisions_is_recorded_and_limited(world_id, database, monkeypatch):
    """Otherwise the worker restarts every three seconds for ever, invisibly, and may pay for AI answers each time."""

    def broken(*_):
        raise RuntimeError("collecting decisions failed")

    with transaction() as s:
        s.get_one(World, world_id).status = "running"
    for _ in range(6):
        assert runner.run_next_tick(world_id)
    monkeypatch.setattr(runner.service, "gather_decisions", broken)
    for _ in range(5):
        assert runner.run_next_tick(world_id) is False
    with transaction() as s:
        row = s.scalars(select(SimulationTick).where(SimulationTick.tick == 6)).one()
        assert row.status == "failed" and "collecting decisions failed" in row.error
        assert s.get_one(World, world_id).status == "halted"


def test_a_failing_tick_is_rolled_back_retried_and_finally_halts(world_id, database, monkeypatch):
    real = runner.cycle.economy.update_markets
    calls = {"left": 2}

    def flaky(ctx):
        real(ctx)
        ctx.ledger.flush()
        if calls["left"]:
            calls["left"] -= 1
            raise RuntimeError("power cut")

    monkeypatch.setattr(runner.cycle.economy, "update_markets", flaky)
    with transaction() as s:
        s.get_one(World, world_id).status = "running"
    assert [runner.run_next_tick(world_id) for _ in range(3)] == [False, False, True]
    with transaction() as s:
        assert s.scalar(text("select attempts from simulation_ticks where tick = 0")) == 3
        assert s.scalar(text("select count(*) from market_prices where day = 1")) == 10
        assert reconcile(s, world_id) == []
