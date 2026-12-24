"""Twelve CEOs who press every button at random. Companies may collapse; the world and its books may not."""

import pytest
import reckless_ceo
from invariants import impossible
from sqlalchemy import select, text

from chaos.db import transaction
from chaos.ledger.service import reconcile
from chaos.models import AgentDecision, DecisionAction, World
from chaos.worker import runner
from chaos.world.genesis import create_world


def play(seed: int, days: int, monkeypatch) -> int:
    monkeypatch.setattr(runner.service, "gather_decisions", reckless_ceo.gather_decisions)
    with transaction() as s:
        world = create_world(s, seed=seed, population=60)
        world.status, world_id = "running", world.id
    for day in range(1, days + 1):
        for _ in range(24):
            assert runner.run_next_tick(world_id), f"a tick failed on day {day}"
        with transaction() as s:
            assert reconcile(s, world_id) == [], f"day {day}"
            assert impossible(s) == [], f"day {day}"
    return world_id


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_reckless_companies_cannot_break_the_world(database, monkeypatch, seed):
    world_id = play(seed, 12, monkeypatch)
    with transaction() as s:
        unexpected = s.execute(
            text("select type, parameters::text from decision_actions where detail = 'the action could not be completed'")
        ).all()
        assert [u for u in unexpected if u.type not in ("respond_proposal",)] == [], "an action handler crashed"
        assert s.get_one(World, world_id).current_tick == 12 * 24 - 1


def test_reckless_worlds_replay_identically(database, monkeypatch):
    hashes = []
    for _ in range(2):
        world_id = play(5, 8, monkeypatch)
        with transaction() as s:
            hashes.append(s.scalars(text("select state_hash from economy_snapshots where world_id = :w order by day"), {"w": world_id}).all())
            s.get_one(World, world_id).status = "archived"
    assert hashes[0] == hashes[1]


@pytest.mark.stress
@pytest.mark.parametrize("seed", range(10, 16))
def test_reckless_companies_for_a_long_time(database, monkeypatch, seed):
    play(seed, 45, monkeypatch)


def test_an_action_with_a_malformed_company_does_not_stop_the_day(world_id, monkeypatch):
    """Refused actions are stored as the model wrote them, and everything that reads them later has to cope."""

    def decide(world_id, day):
        reckless_ceo.gather_decisions(world_id, day)
        with transaction() as s:
            for d in s.scalars(select(AgentDecision).where(AgentDecision.day == day)):
                for position, company_id in enumerate(([1], {"id": 1}, "1", None, 1.5), start=50):
                    raw = {"type": "visit_business", "company_id": company_id, "purpose": "network"}
                    s.add(DecisionAction(decision_id=d.id, position=position, type=raw["type"], parameters=raw))

    monkeypatch.setattr(runner.service, "gather_decisions", decide)
    with transaction() as s:
        s.get_one(World, world_id).status = "running"
    for _ in range(48):
        assert runner.run_next_tick(world_id)
