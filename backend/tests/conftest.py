"""Shared fixtures. Every test gets its own PostgreSQL database, cloned from a migrated template.

The server is taken from CHAOS_TEST_DATABASE_URL (default: chaos:chaos@localhost:5432/postgres). The role must be
allowed to create databases. Only databases this run creates, named `novara_test_<pid>_*`, are ever dropped.
"""

import os
import sys
import time
from collections.abc import Iterator
from itertools import count
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from chaos import config, db

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).parent))  # shared helpers: invariants.py, reckless_ceo.py
SERVER = make_url(os.environ.get("CHAOS_TEST_DATABASE_URL", "postgresql+psycopg://chaos:chaos@localhost:5432/postgres"))
PREFIX = f"novara_test_{os.getpid()}"
WORLD_SEED = 7
WORLD_POPULATION = 60
_numbers = count(1)


def _url(name: str) -> str:
    return SERVER.set(database=name).render_as_string(hide_password=False)


def _admin(*statements: str) -> None:
    engine = create_engine(SERVER, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            for statement in statements:
                for attempt in range(20):
                    try:
                        connection.execute(text(statement))
                        break
                    except ProgrammingError as error:  # autovacuum belongs to the superuser; wait until it has moved on
                        if "permission denied to terminate" not in str(error) or attempt == 19:
                            raise
                        time.sleep(0.25)
    finally:
        engine.dispose()


def _create(name: str, template: str) -> None:
    """Clone a template. PostgreSQL refuses while anyone is connected to it, so stragglers are disconnected first."""
    _admin(
        f"select pg_terminate_backend(pid) from pg_stat_activity where datname = '{template}'",
        f'create database "{name}" template "{template}"',
    )


def _forget() -> None:
    """Drop cached settings and connections, so the next call reads the environment again."""
    if db.get_engine.cache_info().currsize:
        db.get_engine().dispose()
    db.session_factory.cache_clear()
    db.get_engine.cache_clear()
    config.get_settings.cache_clear()


@pytest.fixture(scope="session")
def migrated_template() -> Iterator[str]:
    name = f"{PREFIX}_migrated"
    _admin(f'create database "{name}"')
    alembic = Config(str(BACKEND / "alembic.ini"))
    patch = pytest.MonkeyPatch()
    try:
        patch.setenv("CHAOS_DATABASE_URL", _url(name))
        _forget()
        command.upgrade(alembic, "head")
        _forget()
        yield name
    finally:
        patch.undo()
        _forget()
        _admin(f'drop database if exists "{name}" with (force)')


@pytest.fixture(scope="session")
def world_template(migrated_template: str) -> Iterator[tuple[str, int]]:
    from chaos.world.genesis import create_world

    name = f"{PREFIX}_world"
    _create(name, migrated_template)
    try:
        engine = create_engine(_url(name))
        with Session(engine) as session, session.begin():
            world_id = create_world(session, seed=WORLD_SEED, population=WORLD_POPULATION).id
        engine.dispose()
        yield name, world_id
    finally:
        _admin(f'drop database if exists "{name}" with (force)')


def _clone(template: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    name = f"{PREFIX}_{next(_numbers)}"
    _create(name, template)
    monkeypatch.setenv("CHAOS_DATABASE_URL", _url(name))
    monkeypatch.setenv("CHAOS_AI_PROVIDER", "mock")
    monkeypatch.delenv("CHAOS_ANTHROPIC_API_KEY", raising=False)
    _forget()
    try:
        yield _url(name)
    finally:
        _forget()
        _admin(f'drop database if exists "{name}" with (force)')


@pytest.fixture
def database(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """URL of a private, migrated database. It holds a world only when the test also asks for `world_id`."""
    wants_world = "world_id" in request.fixturenames
    template = request.getfixturevalue("world_template")[0] if wants_world else request.getfixturevalue("migrated_template")
    yield from _clone(template, monkeypatch)


@pytest.fixture
def world_id(world_template: tuple[str, int], database: str) -> int:
    """A committed 60-person world, still paused before its first tick."""
    return world_template[1]


@pytest.fixture
def session(database: str) -> Iterator[Session]:
    with db.session_factory()() as open_session:
        yield open_session
        open_session.rollback()
