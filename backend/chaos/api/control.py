"""Changes an administrator can make to the simulation. The worker reacts to the `worlds` row.

Each call is one short transaction that touches only the columns it means to, records an audit entry, and
announces the change. No financial record can be changed from here.
"""

import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import HTTPException
from psycopg.errors import LockNotAvailable
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import transaction
from ..models import AuditLog, Customer, World, utcnow
from ..world.genesis import create_world, live_world
from .live import notify
from .schemas import ResetIn, SettingsPatch

RESET_PHRASE = "RESET NOVARA"
MAX_QUEUED_STEPS = 720


@contextmanager
def _transaction() -> Iterator[Session]:
    try:
        with transaction() as session:
            session.execute(text("set local lock_timeout = '3s'"))
            yield session
    except OperationalError as error:
        if isinstance(error.orig, LockNotAvailable):
            raise HTTPException(503, "The simulation is busy. Try again in a moment.", {"Retry-After": "3"}) from error
        raise


@contextmanager
def _world(action: str, detail: dict[str, Any]) -> Iterator[World]:
    with _transaction() as session:
        current = select(World).where(World.status != "archived").order_by(World.id.desc()).limit(1).with_for_update()
        # If this waited for a reset, the row it waited for is archived now and the new world shows on a second look.
        world = session.scalar(current) or session.scalar(current)
        if world is None:
            raise HTTPException(404, "No world exists yet.")
        yield world
        session.add(AuditLog(world_id=world.id, actor="admin", action=action, detail=detail))
        notify(session, {"type": "world", "world_id": world.id})


def run() -> None:
    with _world("simulation.run", {}) as world:
        if world.status != "running":
            world.status, world.next_tick_at, world.last_error, world.step_requests = "running", utcnow(), None, 0


def pause() -> None:
    """Stops the clock, and drops queued single steps too."""
    with _world("simulation.pause", {}) as world:
        world.step_requests = 0
        if world.status == "running":
            world.status = "paused"


def set_speed(speed: float) -> None:
    with _world("simulation.speed", {"speed": speed}) as world:
        world.speed = speed
        if world.status == "running":
            world.next_tick_at = utcnow()  # do not sit out a wait computed at the old speed


def step(hours: int) -> None:
    with _world("simulation.step", {"hours": hours}) as world:
        if world.status != "paused":
            raise HTTPException(409, "Pause the simulation before stepping through it.")
        if world.step_requests + hours > MAX_QUEUED_STEPS:
            raise HTTPException(409, f"At most {MAX_QUEUED_STEPS} steps can be queued.")
        world.step_requests += hours


def update_settings(patch: SettingsPatch) -> None:
    values = {k: v for k, v in patch.model_dump(exclude_unset=True).items() if v is not None}
    if not values:
        raise HTTPException(422, "No settings to change.")
    with _world("world.settings", {k: str(v) for k, v in values.items()}) as world:
        for name, value in values.items():
            setattr(world, name, value)


def reset(request: ResetIn) -> None:
    """Archive the current world and create a new one. The old world's history stays in the database."""
    if request.confirm != RESET_PHRASE:
        raise HTTPException(422, f'Type "{RESET_PHRASE}" to confirm.')
    with _transaction() as session:
        # Serialises resets, including the first one, when there is no row to lock yet.
        session.execute(text("select pg_advisory_xact_lock(hashtext('chaos.world.reset'))"))
        old = live_world(session)
        if old:
            session.refresh(old, with_for_update=True)
            old.status, old.next_tick_at, old.step_requests = "archived", None, 0
            session.flush()
        population = request.population
        if population is None and old:
            population = session.scalar(select(func.count()).where(Customer.world_id == old.id))
        seed = request.seed if request.seed is not None else secrets.randbelow(2**31)
        world = create_world(
            session, seed=seed, population=population or get_settings().population, speed=old.speed if old else get_settings().speed
        )
        detail = {"previous_world_id": old.id if old else None, "seed": seed, "population": population}
        session.add(AuditLog(world_id=world.id, actor="admin", action="world.reset", detail=detail))
        notify(session, {"type": "world", "world_id": world.id})
