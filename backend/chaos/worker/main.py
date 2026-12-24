"""The background worker: one process that keeps the live world's clock running, with or without anyone watching."""

import logging
import signal
import threading
from datetime import timedelta

from sqlalchemy import text

from ..config import get_settings
from ..db import get_engine, transaction
from ..models import World, utcnow
from ..world.genesis import create_world, live_world
from .runner import run_next_tick

log = logging.getLogger(__name__)
ADVISORY_LOCK = 0x4E4F56  # "NOV"
HEARTBEAT_SECONDS = 10


def ensure_world() -> int:
    settings = get_settings()
    with transaction() as session:
        session.execute(text("select pg_advisory_xact_lock(:k)"), {"k": ADVISORY_LOCK + 1})
        world = live_world(session)
        if world is None:
            world = create_world(session, seed=settings.world_seed, population=settings.population, speed=settings.speed)
            if settings.autostart:
                world.status, world.next_tick_at = "running", utcnow()
            log.info("created world %s", world.id)
        return world.id


def due(world: World) -> bool:
    if world.status == "running":
        return world.next_tick_at is None or world.next_tick_at <= utcnow()
    return world.status == "paused" and world.step_requests > 0


def advance() -> bool:
    """One pass of the loop. Returns True if a tick ran."""
    with transaction() as session:
        world = live_world(session)
        if world is None or not due(world):
            return False
        world_id, stepping, planned = world.id, world.status == "paused", world.next_tick_at
    ran = run_next_tick(world_id)
    with transaction() as session:
        world = session.get(World, world_id, with_for_update=True)
        if world is None or not ran:  # a failed step stays queued; the runner decides when to give up
            return ran
        world.worker_heartbeat = utcnow()  # at high speed the ticks leave the heartbeat thread little room
        if stepping:
            world.step_requests = max(0, world.step_requests - 1)
        else:
            interval = timedelta(seconds=60 / world.speed)
            # Keep a steady beat, but never try to catch up on time lost to downtime or slow AI calls.
            world.next_tick_at = max((planned or utcnow()) + interval, utcnow() if interval.total_seconds() < 1 else utcnow() - interval)
    return ran


def _heartbeat(stop: threading.Event) -> None:
    """Separate thread, so the worker counts as alive during long AI calls. Skips a beat rather than wait for a lock."""
    while not stop.is_set():
        try:
            with transaction() as session:
                beat = session.execute(
                    text("update worlds set worker_heartbeat = now() where id = "
                         "(select id from worlds where status <> 'archived' order by id desc limit 1 for update skip locked) returning id")
                ).first()
            stop.wait(HEARTBEAT_SECONDS if beat else 1)
            continue
        except Exception:
            log.exception("heartbeat failed")
        stop.wait(HEARTBEAT_SECONDS)


def run_forever() -> None:
    stop = threading.Event()
    for name in ("SIGINT", "SIGTERM"):  # both exist on Windows
        signal.signal(getattr(signal, name), lambda *_: stop.set())
    settings = get_settings()
    while not stop.is_set():
        try:
            # The lock belongs to this connection: if the process dies, PostgreSQL releases it and a standby takes over.
            with get_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as guard:
                while not guard.scalar(text("select pg_try_advisory_lock(:k)"), {"k": ADVISORY_LOCK}):
                    log.info("another worker is active; standing by")
                    if stop.wait(5):
                        return
                log.info("worker is active")
                ensure_world()
                halt = threading.Event()
                beat = threading.Thread(target=_heartbeat, args=(halt,), daemon=True)
                beat.start()
                try:
                    while not stop.is_set():
                        guard.scalar(text("select 1"))  # raises if the lock's connection is gone
                        if not advance():
                            stop.wait(settings.worker_poll_seconds)
                finally:
                    halt.set()
                    beat.join(timeout=5)
        except Exception:
            log.exception("worker loop failed; restarting in 3 seconds")
            stop.wait(3)
