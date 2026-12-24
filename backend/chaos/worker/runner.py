"""Runs ticks exactly once.

Guards, from the outside in:
  1. a PostgreSQL advisory lock elects one worker process (worker/main.py);
  2. `simulation_ticks` is unique per world and tick, and records every attempt;
  3. the tick transaction locks the world row and checks that this tick is still the next one;
  4. ledger entries have unique references derived from the tick.
A crash at any point rolls the tick back completely; the next attempt repeats it with the same random draws."""

import logging
import os
import socket
import time
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..agents import service
from ..config import get_settings
from ..db import transaction
from ..engine import cycle
from ..models import SimulationTick, World, utcnow

log = logging.getLogger(__name__)
WORKER_NAME = f"{socket.gethostname()}:{os.getpid()}"[:120]


def run_next_tick(world_id: int, *, allow_archived: bool = False) -> bool:
    """Run one tick. Returns False if there was nothing to do or the attempt failed (the failure is recorded)."""
    with transaction() as session:
        world = session.get(World, world_id)
        if world is None or (world.status == "archived" and not allow_archived):
            return False
        tick = world.current_tick + 1
    day, hour = tick // 24 + 1, tick % 24
    _record_attempt(world_id, tick, day, hour)
    try:
        if hour == cycle.DECISION_HOUR:
            service.gather_decisions(world_id, day)  # slow; holds no locks and is safe to repeat
        started = time.monotonic()
        with transaction() as session:
            world = session.scalar(select(World).where(World.id == world_id).with_for_update())
            if world is None or world.current_tick != tick - 1 or (world.status == "archived" and not allow_archived):
                return False
            cycle.run_tick(session, world, tick)
            row = session.scalar(select(SimulationTick).where(SimulationTick.world_id == world_id, SimulationTick.tick == tick))
            assert row is not None
            row.status, row.error, row.finished_at = "completed", None, utcnow()
            row.duration_ms = int((time.monotonic() - started) * 1000)
    except Exception as error:
        log.exception("tick %s of world %s failed", tick, world_id)
        _record_failure(world_id, tick, error)
        return False
    if hour == cycle.CLOSE_HOUR and get_settings().ai_news:
        from ..agents import news

        try:
            news.polish(world_id, day)
        except Exception:
            log.exception("news polishing failed; the original articles stand")
    return True


def _record_attempt(world_id: int, tick: int, day: int, hour: int) -> None:
    with transaction() as session:
        statement = insert(SimulationTick).values(
            world_id=world_id, tick=tick, day=day, hour=hour, steps=cycle.steps_for(hour), status="running", attempts=1,
            worker=WORKER_NAME, started_at=utcnow(),
        )
        session.execute(
            statement.on_conflict_do_update(
                index_elements=["world_id", "tick"],
                set_={"attempts": SimulationTick.attempts + 1, "worker": WORKER_NAME, "started_at": utcnow(), "status": "running"},
                where=SimulationTick.status != "completed",
            )
        )


def _record_failure(world_id: int, tick: int, error: Exception) -> None:
    with transaction() as session:
        row = session.scalar(select(SimulationTick).where(SimulationTick.world_id == world_id, SimulationTick.tick == tick))
        world = session.scalar(select(World).where(World.id == world_id).with_for_update())
        if row is None or world is None or row.status == "completed":
            return
        row.status, row.error = "failed", f"{type(error).__name__}: {error}"[:2000]
        world.last_error = f"Day {row.day}, hour {row.hour}: {type(error).__name__}"
        limit = get_settings().tick_max_attempts
        if row.attempts % limit == 0:  # a person has to look; resuming or stepping gives it another round of attempts
            world.step_requests = 0
            if world.status == "running":
                world.status = "halted"
            cycle.publish(session, {"type": "world", "world_id": world_id})
        else:  # wait a little longer after each failure
            world.next_tick_at = utcnow() + timedelta(seconds=min(60, 2 ** (row.attempts % limit)))
