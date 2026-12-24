"""Talks take effect when a meeting ends: exactly once, whatever happens to the worker in that hour."""

import os
import signal
import subprocess
import sys

import pytest
import reckless_ceo
from integration.test_recovery import assert_history_is_sound, current_tick, run_ticks, set_world
from invariants import impossible
from sqlalchemy import select, text

from chaos.agents import service
from chaos.db import transaction
from chaos.models import DecisionAction, Visit, World
from chaos.world.genesis import create_world

# Dies by kill -9 at one exact point of the tick, like a computer that loses power there.
DIE = """
import os, signal, sys
sys.path.insert(0, sys.argv[3])
import reckless_ceo
from chaos.agents import service
from chaos.engine import actions, cycle
from chaos.worker import runner
service.gather_decisions = reckless_ceo.gather_decisions
die = lambda: os.kill(os.getpid(), signal.SIGKILL)
def then_die(function):
    def wrapped(*args, **kwargs):
        function(*args, **kwargs)
        die()
    return wrapped
point = sys.argv[2]
if point == "halfway the meeting":
    actions._settle = then_die(actions._settle)
if point == "before the commit":
    cycle.run_tick = then_die(cycle.run_tick)
runner.run_next_tick(int(sys.argv[1]))
die()
"""
POINTS = ["halfway the meeting", "before the commit", "after the commit"]


def outcome(world_id):
    """What the talks led to, without ids that two worlds do not share."""
    queries = [
        "select e.name, b.balance from bank_accounts b join entities e on e.id = b.entity_id where e.world_id = :w order by e.id",
        "select c.name, v.day, v.kind, v.start_tick, v.status, v.outcome from visits v join companies c on c.id = v.company_id "
        "where v.world_id = :w order by v.id",
        "select c.name, p.kind, p.amount, p.day, p.status from proposals p join companies c on c.id = p.from_company_id "
        "where p.world_id = :w order by p.id",
        "select c.name, s.day_signed from (select company_id, start_day as day_signed, id from supplier_contracts) s "
        "join companies c on c.id = s.company_id where c.world_id = :w order by s.id",
        r"select a.type, a.status, regexp_replace(a.detail, '(company|supplier|product|proposal|loan|property) \d+', '\1', 'g') from decision_actions a join agent_decisions d on d.id = a.decision_id where d.world_id = :w order by a.id",
    ]
    with transaction() as s:
        return [s.execute(text(q), {"w": world_id}).all() for q in queries]


def next_talk(world_id):
    """The hour in which the next open talk ends."""
    with transaction() as s:
        return s.scalar(
            select(Visit.end_tick).join(DecisionAction, DecisionAction.id == Visit.decision_action_id)
            .where(Visit.world_id == world_id, DecisionAction.status == "pending").order_by(Visit.end_tick).limit(1)
        )


def test_a_worker_killed_as_a_meeting_ends_books_the_result_once(world_id, monkeypatch):
    monkeypatch.setattr(service, "gather_decisions", reckless_ceo.gather_decisions)
    set_world(world_id, status="running")
    kills = 0
    while kills < 9:
        end = next_talk(world_id)
        if end is None or end - 1 > current_tick(world_id):
            run_ticks(world_id, 1)
            assert current_tick(world_id) < 24 * 15, "no talks to interrupt"
            continue
        point = POINTS[kills % 3]
        helpers = os.path.dirname(reckless_ceo.__file__)
        done = subprocess.run([sys.executable, "-c", DIE, str(world_id), point, helpers], env=os.environ.copy(), check=False, capture_output=True)
        assert done.returncode == -signal.SIGKILL, done.stderr.decode()[-500:]
        assert current_tick(world_id) == (end if point == "after the commit" else end - 1), point
        if point != "after the commit":
            assert next_talk(world_id) == end, "half a meeting was kept"
            run_ticks(world_id, 1)
        kills += 1
    while current_tick(world_id) % 24 != 23:
        run_ticks(world_id, 1)
    assert_history_is_sound(world_id)
    with transaction() as s:
        assert impossible(s) == []
        reached, seed = current_tick(world_id), s.get_one(World, world_id).seed
        population = s.scalar(text("select count(*) from customers where world_id = :w"), {"w": world_id})
    interrupted = outcome(world_id)
    assert len(interrupted[2]) + len(interrupted[3]) > 0
    set_world(world_id, status="archived")
    with transaction() as s:
        control = create_world(s, seed=seed, population=population)
        control.status = "running"
        control_id = control.id
    run_ticks(control_id, reached + 1)
    for mine, theirs in zip(outcome(control_id), interrupted, strict=True):
        assert mine == theirs


@pytest.mark.parametrize("hours", ["at once", "at the same meeting hour"])
def test_two_buyers_with_offers_in_the_same_hour(world_id, monkeypatch, hours):
    """Both offers arrive; the owner accepts both; only one sale can happen."""
    from unit.conftest import Bench

    from chaos.engine import actions, economy, visits
    from chaos.ledger.service import reconcile
    from chaos.models import Proposal

    if hours == "at once":
        monkeypatch.setattr(visits, "plan_day", lambda ctx, done, talks: talks)
    with transaction() as s:
        bench = Bench(s, world_id)
        economy.update_conditions(bench.ctx)
        economy.calculate_demand(bench.ctx)
        economy.update_markets(bench.ctx)
        bench.at(1, 6)
        a, b, target = (bench.found(i) for i in range(3))
        bench.product(target)
        for buyer in (a, b):
            bench.grant(buyer, "12000")
        bench.at(2, 6)
        rows = [bench.act(buyer, {"type": "propose_acquisition", "company_id": target.id, "amount": "15000"}, talks=False)[0] for buyer in (a, b)]
        for visit in s.scalars(select(Visit).where(Visit.day == 2, Visit.kind == "meeting")):
            visit.start_tick, visit.end_tick = 24 + 12, 24 + 13
        s.flush()
        for hour in range(8, 22):
            actions.hold_meetings(bench.at(2, hour))
        assert [r.status for r in rows] == ["executed", "executed"], [r.detail for r in rows]
        offers = s.scalars(select(Proposal).order_by(Proposal.id)).all()
        assert {o.from_company_id for o in offers} == {a.id, b.id}
        linked = s.scalars(select(Visit.proposal_id).where(Visit.day == 2, Visit.kind == "meeting")).all()
        assert sorted(linked) == ([] if hours == "at once" else [o.id for o in offers])
        bench.at(3, 6)
        answers = bench.act(target, *({"type": "respond_proposal", "proposal_id": o.id, "accept": True} for o in offers))
        assert [r.status == "executed" for r in answers].count(True) == 1, [(r.status, r.detail) for r in answers]
        s.flush()
        s.refresh(target)
        assert target.status == "acquired"
        assert [o.status for o in offers].count("accepted") == 1 and "pending" not in [o.status for o in offers]
        bench.ctx.flush()
        assert reconcile(s, world_id) == []
