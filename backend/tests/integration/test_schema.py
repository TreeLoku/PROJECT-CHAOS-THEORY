"""The migrations build exactly the schema the models describe, and can be undone."""

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from chaos import db
from chaos.models import Base

ALEMBIC = Path(__file__).resolve().parents[2] / "alembic.ini"

REQUIRED_TABLES = """worlds regions companies ceos agents agent_memories agent_decisions products customers employees
bank_accounts ledger_accounts journal_entries journal_lines transactions inventory suppliers markets market_prices
company_finances investments shareholders loans events news_articles simulation_ticks audit_logs""".split()


def test_all_required_tables_exist(database):
    assert set(REQUIRED_TABLES) <= set(inspect(db.get_engine()).get_table_names())


def test_models_and_migrations_agree(database):
    with db.get_engine().connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        differences = compare_metadata(context, Base.metadata)
    assert differences == []


def test_migrations_can_be_undone_and_replayed(database):
    config = Config(str(ALEMBIC))
    command.downgrade(config, "base")
    assert set(inspect(db.get_engine()).get_table_names()) <= {"alembic_version"}
    with db.get_engine().connect() as connection:
        leftovers = connection.scalars(text("select proname from pg_proc where proname like 'chaos%'")).all()
    assert leftovers == []
    command.upgrade(config, "head")
    assert set(REQUIRED_TABLES) <= set(inspect(db.get_engine()).get_table_names())


def test_money_is_never_a_float(database):
    """Every column that holds euros is numeric. The listed float columns are ratios, scores and statistics."""
    money_words = ("balance", "amount", "price", "cost", "cash", "revenue", "salary", "wage", "debit", "credit", "rent",
                   "principal", "outstanding", "valuation", "book_value", "equity", "budget", "profit", "tax")
    not_money = {
        ("suppliers", "price_factor"), ("brands", "price_factor"), ("customers", "price_sensitivity"), ("worlds", "price_level"),
        ("economy_snapshots", "price_index"), ("markets", "budget_weight"), ("regions", "rent_index"),
    }
    with db.get_engine().connect() as connection:
        floats = connection.execute(
            text(
                "select table_name, column_name from information_schema.columns "
                "where table_schema = 'public' and data_type in ('double precision', 'real')"
            )
        ).all()
    suspicious = {(t, c) for t, c in floats if any(word in c for word in money_words)} - not_money
    assert suspicious == set()


def test_every_timestamp_has_a_time_zone(database):
    with db.get_engine().connect() as connection:
        naive = connection.execute(
            text(
                "select table_name, column_name from information_schema.columns "
                "where table_schema = 'public' and data_type = 'timestamp without time zone'"
            )
        ).all()
    assert naive == []


@pytest.mark.parametrize("name", ["journal_entries", "journal_lines", "transactions"])
def test_large_tables_are_indexed_for_daily_queries(database, name):
    columns = [tuple(index["column_names"]) for index in inspect(db.get_engine()).get_indexes(name)]
    assert any("day" in index for index in columns)
