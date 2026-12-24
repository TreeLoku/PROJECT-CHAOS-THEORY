"""Money is neither created nor destroyed, whether the attempt comes through the service or straight at the database."""

from decimal import Decimal

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from chaos.db import transaction
from chaos.ledger.service import InsufficientFunds, Ledger, LedgerError, Line, Movement, reconcile
from chaos.models import BankAccount, Entity, JournalEntry, JournalLine, Transaction, World
from chaos.money import allocate, money

D = Decimal


@pytest.fixture
def parties(session, world_id):
    ids = session.scalars(
        select(Entity.id).where(Entity.world_id == world_id, Entity.kind == "company").order_by(Entity.id).limit(3)
    ).all()
    return list(ids)


def open_ledger(session, world_id, tick=0):
    return Ledger(session, world_id, tick=tick, day=tick // 24 + 1)


def total_cash(session, world_id):
    return session.scalar(
        select(func.sum(BankAccount.balance)).join(Entity, Entity.id == BankAccount.entity_id).where(Entity.world_id == world_id)
    )


def test_a_payment_moves_money_and_keeps_the_books_balanced(session, world_id, parties):
    a, b, _ = parties
    before = total_cash(session, world_id)
    ledger = open_ledger(session, world_id)
    ledger.pay(a, b, D("125.37"), "marketing", "revenue", "marketing", "Campaign")
    ledger.flush()
    assert ledger.cash(a) == D("9874.63") and ledger.cash(b) == D("10125.37")
    assert total_cash(session, world_id) == before
    assert reconcile(session, world_id) == []
    movement = session.scalars(select(Transaction).where(Transaction.kind == "marketing")).one()
    assert (movement.payer_entity_id, movement.payee_entity_id, movement.amount) == (a, b, D("125.37"))


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(lambda a, b: [Line(a, "cash", D(5)), Line(a, "revenue", D(-4))], id="debits differ from credits"),
        pytest.param(lambda a, b: [Line(a, "cash", D(-5)), Line(b, "cash", D(5))], id="balanced overall but not per company"),
        pytest.param(lambda a, b: [Line(a, "cash", D(5)), Line(a, "revenue", D(-5))], id="money from nowhere"),
        pytest.param(lambda a, b: [Line(a, "marketing", D(5)), Line(a, "cash", D(-5))], id="money into nothing"),
        pytest.param(lambda a, b: [Line(a, "wishes", D(5)), Line(a, "revenue", D(-5))], id="unknown account"),
        pytest.param(lambda a, b: [Line(a, "wages", D("0.005")), Line(a, "wages_payable", D("-0.005"))], id="fraction of a cent"),
    ],
)
def test_bad_entries_are_refused_and_change_nothing(session, world_id, parties, build):
    a, b, _ = parties
    ledger = open_ledger(session, world_id)
    before = ledger.balances(a), ledger.balances(b)
    with pytest.raises(LedgerError):
        ledger.post("bad", "bad", build(a, b))
    ledger.flush()
    assert (ledger.balances(a), ledger.balances(b)) == before
    assert reconcile(session, world_id) == []


def test_movements_must_explain_the_change_in_cash(session, world_id, parties):
    a, b, c = parties
    lines = [Line(a, "marketing", D(5)), Line(a, "cash", D(-5)), Line(b, "cash", D(5)), Line(b, "revenue", D(-5))]
    ledger = open_ledger(session, world_id)
    for movements in ([], [Movement(a, b, D(4), "x")], [Movement(a, c, D(5), "x")], [Movement(b, a, D(-5), "x")]):
        with pytest.raises(LedgerError):
            ledger.post("bad", "bad", lines, movements)


def test_nobody_can_overspend(session, world_id, parties):
    a, b, _ = parties
    ledger = open_ledger(session, world_id)
    with pytest.raises(InsufficientFunds):
        ledger.pay(a, b, D("10000.01"), "marketing", "revenue", "marketing", "Too much")
    ledger.pay(a, b, D("10000.00"), "marketing", "revenue", "marketing", "Everything")
    with pytest.raises(InsufficientFunds):
        ledger.pay(a, b, D("0.01"), "marketing", "revenue", "marketing", "One cent more")
    ledger.flush()
    assert reconcile(session, world_id) == []


def test_replaying_a_tick_cannot_post_it_twice(world_id, database):
    def run_tick():
        with transaction() as s:
            a, b = s.scalars(select(Entity.id).where(Entity.kind == "company").order_by(Entity.id).limit(2)).all()
            ledger = open_ledger(s, world_id, tick=5)
            ledger.pay(a, b, D(10), "marketing", "revenue", "marketing", "Campaign")
            ledger.flush()

    run_tick()
    with pytest.raises(IntegrityError):
        run_tick()
    with transaction() as s:
        assert s.scalar(select(func.count()).select_from(JournalEntry).where(JournalEntry.tick == 5)) == 1
        assert reconcile(s, world_id) == []


def test_a_crash_before_commit_leaves_no_trace(world_id, database):
    with pytest.raises(RuntimeError), transaction() as s:
        a, b = s.scalars(select(Entity.id).where(Entity.kind == "company").order_by(Entity.id).limit(2)).all()
        ledger = open_ledger(s, world_id)
        ledger.pay(a, b, D(10), "marketing", "revenue", "marketing", "Campaign")
        ledger.flush()
        raise RuntimeError("power cut")
    with transaction() as s:
        assert s.scalar(select(func.count()).select_from(JournalEntry).where(JournalEntry.tick == 0)) == 0
        assert reconcile(s, world_id) == []


@pytest.mark.parametrize("table", ["journal_entries", "journal_lines", "transactions"])
@pytest.mark.parametrize("statement", ["update {t} set day = day + 1", "delete from {t}", "truncate {t} cascade"])
def test_history_cannot_be_rewritten(session, world_id, parties, table, statement):
    a, b, _ = parties
    ledger = open_ledger(session, world_id)
    ledger.pay(a, b, D(10), "marketing", "revenue", "marketing", "Campaign")
    ledger.flush()
    with pytest.raises(DBAPIError, match="append-only"):
        session.execute(text(statement.format(t=table)))


def test_the_database_refuses_an_unbalanced_entry(session, world_id, parties):
    line = session.scalars(select(JournalLine).where(JournalLine.entity_id == parties[0]).limit(1)).one()
    with pytest.raises(DBAPIError, match="does not balance"):
        session.execute(
            text("insert into journal_lines (entry_id, account_id, entity_id, day, debit, credit) values (:e, :a, :n, 0, 5, 0)"),
            {"e": line.entry_id, "a": line.account_id, "n": line.entity_id},
        )


def test_the_database_refuses_an_overdraft(session, world_id, parties):
    with pytest.raises(IntegrityError, match="no_overdraft"):
        session.execute(text("update bank_accounts set balance = -0.01 where entity_id = :e"), {"e": parties[0]})


@pytest.mark.parametrize(
    "tamper",
    [
        "update bank_accounts set balance = balance + 1 where entity_id = :e",
        "update ledger_accounts set balance = balance + 1 where entity_id = :e and code = 'cash'",
        "update worlds set money_supply = money_supply + 1",
    ],
)
def test_reconcile_notices_tampering(session, world_id, parties, tamper):
    assert reconcile(session, world_id) == []
    session.execute(text(tamper), {"e": parties[0]} if ":e" in tamper else {})
    assert reconcile(session, world_id) != []


payments = st.lists(
    st.tuples(st.integers(0, 2), st.integers(0, 2), st.decimals("0.01", "9000", places=2)), min_size=1, max_size=25
)


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(payments=payments)
def test_any_sequence_of_payments_conserves_money(session, world_id, parties, payments):
    supply = session.get_one(World, world_id).money_supply
    try:
        ledger = open_ledger(session, world_id)
        for payer, payee, amount in payments:
            if payer == payee:
                continue
            try:
                ledger.pay(parties[payer], parties[payee], amount, "marketing", "revenue", "marketing", "Any")
            except InsufficientFunds:
                assert ledger.cash(parties[payer]) < amount
            assert ledger.money_supply() == supply
            assert all(ledger.cash(p) >= 0 for p in parties)
        ledger.flush()
        assert reconcile(session, world_id) == []
    finally:
        session.rollback()


@given(
    total=st.decimals("0", "1000000", places=2),
    weights=st.lists(st.decimals("0", "1000", places=3), min_size=1, max_size=20),
)
def test_splitting_an_amount_loses_no_cents(total, weights):
    parts = allocate(total, weights)
    if sum(weights) > 0:
        assert sum(parts) == total
        assert all(part >= 0 and part == money(part) for part in parts)
