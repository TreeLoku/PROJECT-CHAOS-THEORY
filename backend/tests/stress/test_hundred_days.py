"""The repeatable stress scenario: 100 virtual days, checked every day. Run with `pytest -m stress -s`.

STRESS_DAYS, STRESS_POPULATION and STRESS_SEED change the scenario. The report shows how the economy and the speed develop.
"""

import json
import os
import statistics
import time
from pathlib import Path

import pytest
from invariants import impossible
from sqlalchemy import select, text

from chaos.db import transaction
from chaos.ledger.service import reconcile
from chaos.models import World
from chaos.worker import runner
from chaos.world.genesis import create_world

DAYS = int(os.environ.get("STRESS_DAYS", "100"))
POPULATION = int(os.environ.get("STRESS_POPULATION", "600"))
SEED = int(os.environ.get("STRESS_SEED", "20260101"))
REPORT = Path(os.environ.get("STRESS_REPORT", Path(__file__).resolve().parents[2] / "quality" / "runs" / "stress.json"))

FACTS = {
    "active": "select count(*) from companies where world_id = :w and status in ('active','distressed')",
    "bankrupt": "select count(*) from companies where world_id = :w and status = 'bankrupt'",
    "acquired": "select count(*) from companies where world_id = :w and status = 'acquired'",
    "company_cash": "select coalesce(sum(b.balance),0) from companies c join bank_accounts b on b.entity_id = c.entity_id where c.world_id = :w",
    "household_cash": "select sum(b.balance) from bank_accounts b join entities e on e.id = b.entity_id where e.world_id = :w and e.kind = 'household'",
    "government_cash": "select sum(b.balance) from bank_accounts b join entities e on e.id = b.entity_id where e.world_id = :w and e.kind = 'government'",
    "bank_cash": "select sum(b.balance) from bank_accounts b join entities e on e.id = b.entity_id where e.world_id = :w and e.kind = 'bank'",
    "incumbent_cash": "select sum(b.balance) from bank_accounts b join entities e on e.id = b.entity_id where e.world_id = :w and e.kind = 'general'",
    "sales_today": "select coalesce(sum(amount),0) from transactions where world_id = :w and kind = 'sale' and day = :d",
    "unemployed": "select count(*) from employees where world_id = :w and status = 'unemployed'",
    "products": "select count(*) from products where world_id = :w and status = 'active'",
    "journal_lines": "select count(*) from journal_lines",
    "database_mb": "select pg_database_size(current_database()) / 1048576",
}


@pytest.mark.stress
def test_hundred_days(database):
    with transaction() as s:
        world = create_world(s, seed=SEED, population=POPULATION)
        world.status = "running"
        world_id, supply = world.id, world.money_supply
    history, tick_ms = [], []
    started = time.perf_counter()
    for day in range(1, DAYS + 1):
        day_started = time.perf_counter()
        for _ in range(24):
            before = time.perf_counter()
            assert runner.run_next_tick(world_id)
            tick_ms.append((time.perf_counter() - before) * 1000)
        seconds = time.perf_counter() - day_started
        with transaction() as s:
            assert reconcile(s, world_id) == [], f"day {day}"
            assert impossible(s) == [], f"day {day}"
            assert s.scalar(select(World.money_supply).where(World.id == world_id)) == supply
            facts = {k: s.scalar(text(q), {"w": world_id} | ({"d": day} if ":d" in q else {})) for k, q in FACTS.items()}
        history.append({"day": day, "seconds": round(seconds, 2), **{k: float(v or 0) for k, v in facts.items()}})
        if day % 10 == 0:
            print(json.dumps(history[-1]), flush=True)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    cuts = statistics.quantiles(tick_ms, n=100)
    summary = {
        "days": DAYS, "population": POPULATION, "seed": SEED, "total_seconds": round(time.perf_counter() - started, 1),
        "tick_ms_median": round(cuts[49], 1), "tick_ms_p99": round(cuts[98], 1), "tick_ms_max": round(max(tick_ms), 1),
        "first_10_days_seconds": round(sum(h["seconds"] for h in history[:10]), 1),
        "last_10_days_seconds": round(sum(h["seconds"] for h in history[-10:]), 1),
    }
    REPORT.write_text(json.dumps({"summary": summary, "history": history}, indent=1))
    print(json.dumps(summary))

    assert max(tick_ms) < 60_000, "a virtual hour must take less than the real minute it stands for"
    assert summary["last_10_days_seconds"] < 4 * max(summary["first_10_days_seconds"], 1), "the simulation slows down as history grows"
    assert history[-1]["active"] > 0 and history[-1]["sales_today"] > 0, "the economy died"
