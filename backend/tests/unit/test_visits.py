"""CEOs go where their decisions take them, and talks count when they end."""

import itertools
from decimal import Decimal

import pytest
from sqlalchemy import select

from chaos.engine import actions, insolvency, reports
from chaos.models import DecisionAction, Proposal, SupplierContract, Visit
from chaos.world.names import real_names


def visits(bench, **where):
    bench.session.flush()
    return bench.session.scalars(select(Visit).filter_by(**where).order_by(Visit.start_tick, Visit.id)).all()


def pass_the_day(bench):
    for hour in range(8, 22):
        actions.hold_meetings(bench.at(bench.ctx.day, hour))
    bench.session.flush()


def supplier_offer(bench, resource="grain", **values):
    supplier = next(s for s in bench.ctx.suppliers if bench.ctx.resources[s.resource_id].key == resource)
    return {"type": "negotiate_supplier", "supplier_id": supplier.id, "discount_pct": 1, "daily_volume": 200, "term_days": 30, **values}


def second_day(bench, *indexes):
    companies = [bench.found(i) for i in indexes]
    bench.at(2, 6)
    return companies


def test_a_contract_is_signed_at_the_meeting_and_not_before(bench):
    company, = second_day(bench, 0)
    row, = bench.act(company, supplier_offer(bench), talks=False)
    visit, = visits(bench, day=2)
    assert (row.status, visit.status, visit.kind) == ("pending", "planned", "supplier")
    assert bench.session.scalar(select(SupplierContract)) is None
    while bench.ctx.tick < visit.end_tick - 1:
        actions.hold_meetings(bench.at(2, bench.ctx.hour + 1))
    assert (row.status, visit.status) == ("pending", "under_way")
    actions.hold_meetings(bench.at(2, bench.ctx.hour + 1))
    assert (row.status, visit.status) == ("executed", "completed")
    assert bench.session.scalar(select(SupplierContract)).company_id == company.id
    assert "signed" in visit.outcome


def test_an_offer_reaches_the_other_ceo_in_person(bench):
    a, b = second_day(bench, 0, 1)
    row, = bench.act(a, {"type": "propose_partnership", "company_id": b.id, "kind": "co_marketing"}, talks=False)
    assert bench.session.scalar(select(Proposal)) is None
    pass_the_day(bench)
    visit = next(v for v in visits(bench, day=2) if v.kind == "meeting")
    offer = bench.session.scalar(select(Proposal))
    assert (visit.other_company_id, visit.proposal_id, row.status) == (b.id, offer.id, "executed")
    assert visit.property_id in {p.id for p in bench.ctx.leases[b.id]}


def test_nobody_is_in_two_places_at_once(bench):
    companies = second_day(bench, 0, 1, 2, 3)
    a = companies[0]
    bench.act(a, supplier_offer(bench), supplier_offer(bench, "timber"), *(
        {"type": "propose_partnership", "company_id": c.id, "kind": "co_marketing"} for c in companies[1:]), {"type": "take_loan", "amount": "500", "term_days": 30}, talks=False)
    hours = {}
    for v in visits(bench, day=2):
        for company_id in filter(None, (v.company_id, v.other_company_id)):
            hours.setdefault(company_id, []).append(v.start_tick)
        assert 24 + 9 <= v.start_tick < v.end_tick <= 24 + 18
    for starts in hours.values():
        starts.sort()
        assert all(later - earlier >= 3 for earlier, later in itertools.pairwise(starts)), "no time to travel"
    pass_the_day(bench)
    assert not bench.session.scalars(select(DecisionAction).where(DecisionAction.status == "pending")).all()
    assert len(bench.session.scalars(select(Proposal)).all()) == 3, "a talk without a free hour is settled at once"


def test_cash_is_checked_again_at_the_meeting(bench, books_balance):
    a, b = second_day(bench, 0, 1)
    row, = bench.act(a, {"type": "propose_investment", "company_id": b.id, "amount": "3000"}, talks=False)
    bench.ctx.pay(a.entity_id, bench.ctx.general, bench.ctx.cash(a) - 10, "operations", "revenue", "test", "spend")
    pass_the_day(bench)
    assert row.status == "failed"
    visit = next(v for v in visits(bench, day=2) if v.kind == "meeting")
    assert visit.outcome.startswith("No result")
    assert bench.session.scalar(select(Proposal)) is None
    books_balance()


@pytest.mark.parametrize("victim", [0, 1])
def test_a_company_that_fails_before_the_meeting_leaves_nothing_pending(bench, books_balance, victim):
    companies = second_day(bench, 0, 1)
    row, = bench.act(companies[0], {"type": "propose_partnership", "company_id": companies[1].id, "kind": "co_marketing"}, talks=False)
    insolvency.liquidate(bench.ctx, companies[victim])
    pass_the_day(bench)
    assert row.status in ("failed", "rejected")
    gone = {v.status for v in visits(bench, day=2, company_id=companies[victim].id)}
    assert gone <= {"cancelled"}, "a closed company goes nowhere"
    assert {v.status for v in visits(bench, day=2, company_id=companies[1 - victim].id)} <= {"completed"}
    assert bench.session.scalar(select(Proposal)) is None
    books_balance()


def test_a_look_around_teaches_the_ceo_only_what_is_true(bench):
    a, b = second_day(bench, 0, 1)
    product = bench.product(b)
    row, = bench.act(a, {"type": "visit_business", "company_id": b.id, "purpose": "observe"})
    assert product.name not in row.detail  # words a rival wrote stay out of the CEO's prompt
    assert f"standard food & dining: €{product.price}" in row.detail and f"quality {product.quality:.0f}" in row.detail
    report = reports.build_report(bench.at(3, 5), a, reports.public_information(bench.ctx))
    assert [v["outcome"] for v in report["visits"] if v["kind"] == "observe"] == [row.detail]


def test_a_courtesy_call_builds_trust_once_a_week(bench):
    a, b = second_day(bench, 0, 1)
    before = bench.ctx.relationship(a.id, b.id).trust
    for day in (2, 3):
        bench.at(day, 6)
        bench.act(a, {"type": "visit_business", "company_id": b.id, "purpose": "network"})
    assert bench.ctx.relationship(a.id, b.id).trust == before + 2


def test_every_founder_has_somewhere_to_be(bench):
    companies = second_day(bench, *range(5))
    actions.carry_out_decisions(bench.ctx)  # nobody decided anything today
    assert {v.company_id for v in visits(bench, day=2)} == {c.id for c in companies}
    pass_the_day(bench)
    assert all(v.status == "completed" and v.outcome for v in visits(bench))


def test_visits_never_name_a_real_company(bench):
    company, = second_day(bench, 0)
    bench.act(company, supplier_offer(bench), supplier_offer(bench, "timber", discount_pct=39))
    names = real_names(bench.session, bench.world.id)
    texts = [f"{v.purpose} {v.outcome}" for v in visits(bench)]
    assert len(texts) >= 3
    assert not [t for t in texts for n in names if n in t]


def test_premises_remember_who_left(bench):
    company = bench.found()
    site = bench.ctx.leases[company.id][0]
    bench.grant(company, "0.01")
    insolvency.liquidate(bench.ctx, company)
    assert (site.tenant_company_id, site.last_company_id, site.vacated_day) == (None, company.id, 1)
    assert Decimal(0) == bench.ctx.cash(company)
