"""A new world starts exactly as the specification says."""

from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from chaos.db import transaction
from chaos.ledger.service import reconcile
from chaos.models import (
    Agent,
    BankAccount,
    Ceo,
    Company,
    Customer,
    Employee,
    JournalEntry,
    LedgerAccount,
    Relationship,
    World,
)
from chaos.world.genesis import create_world

CEOS = {"Marcus", "Sophia", "Alex", "Victor", "Isabella", "Daniel", "Elena", "Oliver", "Victoria", "Ethan", "Charlotte", "Adrian"}


def test_twelve_founders_with_exactly_ten_thousand_each(session, world_id):
    assert set(session.scalars(select(Ceo.name))) == CEOS
    balances = session.scalars(select(BankAccount.balance).join(Company, Company.entity_id == BankAccount.entity_id)).all()
    assert balances == [Decimal("10000.00")] * 12
    assert sum(balances) == Decimal("120000.00")


def test_opening_books_balance(session, world_id):
    assert reconcile(session, world_id) == []
    world = session.get_one(World, world_id)
    assert (world.current_tick, world.status) == (-1, "paused")
    assert world.money_supply == session.scalar(select(func.sum(BankAccount.balance)))
    assert set(session.scalars(select(JournalEntry.kind))) == {"genesis"}
    assert session.scalar(select(func.sum(LedgerAccount.balance))) == 0


def test_personalities_differ(session, world_id):
    traits = session.execute(select(Ceo.risk_tolerance, Ceo.innovation, Ceo.competitiveness, Ceo.financial_discipline)).all()
    assert len(set(traits)) == 12
    learned = session.scalars(select(Agent.learned).where(Agent.kind == "ceo")).all()
    assert len({tuple(sorted(t.items())) for t in learned}) == 12


def test_no_company_is_assigned_an_industry(session, world_id):
    companies = session.scalars(select(Company)).all()
    assert all(c.focus_market_id is None and not c.established and c.status == "active" for c in companies)


def test_population_and_relationships_are_complete(session, world_id):
    assert session.scalar(select(func.count()).select_from(Customer)) == 60
    assert session.scalar(select(func.count()).select_from(Employee)) == 60
    assert session.scalar(select(func.count()).select_from(Relationship)) == 12 * 11 // 2


def _fingerprint(session, world_id: int) -> list:
    queries = [
        "select name, segment, income, price_sensitivity, preferences::text, shopping_hour from customers where world_id = :w order by id",
        "select name, skill, salary, status, employer from employees where world_id = :w order by id",
        "select name, daily_rent from properties where world_id = :w order by id",
        "select e.kind, e.name, b.balance from bank_accounts b join entities e on e.id = b.entity_id where e.world_id = :w order by e.id",
    ]
    return [session.execute(text(q), {"w": world_id}).all() for q in queries]


def test_the_same_seed_gives_the_same_world(database):
    with transaction() as s:
        first, second, other = (create_world(s, seed=seed, population=60).id for seed in (11, 11, 12))
        assert _fingerprint(s, first) == _fingerprint(s, second)
        assert _fingerprint(s, first) != _fingerprint(s, other)


@pytest.mark.parametrize("population", [60, 1500])
def test_worlds_of_any_size_reconcile(database, population):
    with transaction() as s:
        assert reconcile(s, create_world(s, seed=3, population=population).id) == []
