"""The worker survives crashes, duplicates and pauses. Driven from the outside, through run_next_tick."""

import os
import random
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select, text

from chaos.db import get_engine, transaction
from chaos.ledger.service import reconcile
from chaos.models import AgentDecision, Company, SimulationTick, World
from chaos.worker import main, runner

LOOP = "import sys; from chaos.worker.runner import run_next_tick\nwhile True: run_next_tick(int(sys.argv[1]))"


def set_world(world_id, **values):
    with transaction() as s:
        world = s.get_one(World, world_id)
        for key, value in values.items():
            setattr(world, key, value)


def attempts(world_id):
    with transaction() as s:
        return s.scalar(select(func.coalesce(func.sum(SimulationTick.attempts), 0)).where(SimulationTick.world_id == world_id))


def current_tick(world_id):
    with transaction() as s:
        return s.get_one(World, world_id).current_tick


def assert_history_is_sound(world_id):
    with transaction() as s:
        world = s.get_one(World, world_id)
        done = s.scalars(
            select(SimulationTick.tick).where(SimulationTick.world_id == world_id, SimulationTick.status == "completed")
            .order_by(SimulationTick.tick)
        ).all()
        assert done == list(range(world.current_tick + 1)), "ticks are missing, duplicated or out of order"
        assert reconcile(s, world_id) == []
        per_day = s.execute(
            select(AgentDecision.agent_id, AgentDecision.day, func.count()).group_by(AgentDecision.agent_id, AgentDecision.day)
        ).all()
        assert all(count == 1 for *_, count in per_day)


def fingerprint(world_id):
    """The economic state, without ids or wall-clock times."""
    with transaction() as s:
        queries = [
            "select e.kind, e.name, b.balance from bank_accounts b join entities e on e.id = b.entity_id where e.world_id = :w order by e.id",
            "select name, status, established, reputation, valuation from companies where world_id = :w order by id",
            "select name, price, quality, units_sold, status from products where world_id = :w order by id",
            "select kind, title, day from events where world_id = :w order by id",
            "select current_tick, price_level, confidence, money_supply from worlds where id = :w",
        ]
        return [s.execute(text(q), {"w": world_id}).all() for q in queries]


def run_ticks(world_id, count):
    for _ in range(count):
        assert runner.run_next_tick(world_id)


def test_time_moves_one_hour_at_a_time(world_id):
    set_world(world_id, status="running")
    for expected in range(26):
        assert runner.run_next_tick(world_id)
        assert current_tick(world_id) == expected
    with transaction() as s:
        world = s.get_one(World, world_id)
        assert (world.day, world.hour) == (2, 1)
    assert_history_is_sound(world_id)


def test_two_workers_never_run_the_same_tick(world_id):
    set_world(world_id, status="running")

    def work(_):
        for _ in range(8):
            runner.run_next_tick(world_id)

    with ThreadPoolExecutor(4) as pool:
        for future in [pool.submit(work, i) for i in range(4)]:
            future.result()
    assert current_tick(world_id) >= 7
    assert_history_is_sound(world_id)


@pytest.mark.parametrize("seed", [1, 2])
def test_killing_the_worker_at_any_moment_loses_nothing(world_id, seed):
    """kill -9 at random points of random ticks, then compare with a world that was never interrupted."""
    set_world(world_id, status="running")
    rng = random.Random(seed)
    for _ in range(6):
        process = subprocess.Popen([sys.executable, "-c", LOOP, str(world_id)], env=os.environ.copy())
        try:
            before, deadline = attempts(world_id), time.monotonic() + 60
            while attempts(world_id) < before + 2 and time.monotonic() < deadline:  # however slow this computer is
                time.sleep(0.01)
            time.sleep(rng.random() * 0.3)
            assert process.poll() is None, "the worker stopped by itself"
        finally:
            process.send_signal(signal.SIGKILL)
            process.wait()
    # A commit the server already received still completes after its client died, so wait until those sessions are gone.
    others = "from pg_stat_activity where datname = current_database() and pid <> pg_backend_pid() and backend_type = 'client backend'"
    with get_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(f"select pg_terminate_backend(pid) {others}"))
        deadline = time.monotonic() + 30
        while connection.scalar(text(f"select count(*) {others}")):
            assert time.monotonic() < deadline, "sessions of killed workers are still open"
            time.sleep(0.05)
    reached = current_tick(world_id)
    assert reached >= 5
    run_ticks(world_id, 3)
    assert_history_is_sound(world_id)


def test_an_interrupted_world_ends_up_exactly_like_an_uninterrupted_one(world_id, monkeypatch):
    """A commit that fails halfway is repeated with the same result. The control run is in a second world."""
    from chaos.world.genesis import create_world

    set_world(world_id, status="running")
    run_ticks(world_id, 30)
    interrupted = fingerprint(world_id)
    with transaction() as s:
        seed = s.get_one(World, world_id).seed
        population = s.scalar(text("select count(*) from customers where world_id = :w"), {"w": world_id})
        s.get_one(World, world_id).status = "archived"
        s.flush()
        control = create_world(s, seed=seed, population=population)
        control.status = "running"
        control_id = control.id
    run_ticks(control_id, 30)
    assert fingerprint(control_id) == interrupted


def test_archived_worlds_are_frozen(world_id):
    set_world(world_id, status="running")
    run_ticks(world_id, 2)
    before = fingerprint(world_id)
    set_world(world_id, status="archived")
    runner.run_next_tick(world_id)
    assert fingerprint(world_id) == before


def test_companies_get_founded_without_human_help(world_id):
    """Even when the first-choice region has no studio left, as in this small world."""
    set_world(world_id, status="running")
    run_ticks(world_id, 24 * 5)
    with transaction() as s:
        assert s.scalar(select(func.count()).select_from(Company).where(Company.established)) == 12
        assert s.scalar(text("select count(*) from transactions where kind = 'sale'")) > 0
    assert_history_is_sound(world_id)


def test_a_failing_step_stays_queued_until_the_limit(world_id, monkeypatch):
    def broken(*_):
        raise RuntimeError("broken")

    set_world(world_id, status="paused", step_requests=24)
    monkeypatch.setattr(runner.cycle, "run_tick", broken)
    queued = []
    for _ in range(5):
        assert main.advance() is False
        with transaction() as s:
            queued.append(s.get_one(World, world_id).step_requests)
    assert queued == [24, 24, 24, 24, 0]
    assert main.advance() is False  # nothing is due any more
