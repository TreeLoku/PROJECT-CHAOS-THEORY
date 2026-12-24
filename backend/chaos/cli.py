"""Command line entry point: `chaos <command>`."""

import argparse
import logging
import math
import sys
import time
from pathlib import Path

from sqlalchemy import select

from .config import get_settings
from .db import transaction


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config(str(Path(__file__).parent.parent / "alembic.ini")), "head")


def create(seed: int | None, population: int | None) -> int:
    from .world.genesis import create_world, live_world

    s = get_settings()
    with transaction() as session:
        if live_world(session):
            sys.exit("A live world already exists. Reset it from the dashboard instead.")
        return create_world(session, seed=seed or s.world_seed, population=population or s.population, speed=s.speed).id


def simulate(days: int, seed: int | None, population: int | None, live: bool) -> None:
    from .ledger.service import reconcile
    from .models import Company, EconomySnapshot, World
    from .worker.runner import run_next_tick
    from .world.genesis import create_world, live_world

    s = get_settings()
    with transaction() as session:
        if live:
            world = live_world(session)
            if world is None or world.status != "paused":
                sys.exit("--live needs a paused live world")
        else:
            world = create_world(session, name="Simulation run", seed=seed or s.world_seed, population=population or s.population)
            world.status = "archived"
        world_id = world.id
    started = time.monotonic()
    for day in range(1, days + 1):
        for _ in range(24):
            if not run_next_tick(world_id, allow_archived=True):
                sys.exit(f"A tick failed on day {day}. See the log and simulation_ticks.")
        with transaction() as session:
            row = session.scalar(
                select(EconomySnapshot).where(EconomySnapshot.world_id == world_id).order_by(EconomySnapshot.day.desc()).limit(1)
            )
            if row and (day % 5 == 0 or day == days):
                print(
                    f"day {row.day:>4}  gdp {row.gdp:>11,.0f}  sales {row.company_revenue:>10,.0f}  profit {row.company_profit:>9,.0f}  "
                    f"valuation {row.company_valuation:>11,.0f}  companies {row.active_companies:>2}  unemployment {row.unemployment:6.1%}  "
                    f"prices {row.price_index:6.1f}",
                    flush=True,
                )
    with transaction() as session:
        print(f"\nWorld {world_id}: {days} days in {time.monotonic() - started:.1f}s\n")
        for c in session.scalars(select(Company).where(Company.world_id == world_id).order_by(Company.valuation.desc(), Company.id)):
            print(f"{c.name:<34} {c.status:<10} {c.valuation:>12,.2f}  reputation {c.reputation:4.0f}")
        problems = reconcile(session, world_id)
        final = session.get(World, world_id)
        print(f"\nMoney supply €{final.money_supply:,.2f}. Books: {'reconciled' if not problems else problems[:5]}")  # type: ignore[union-attr]
        if problems:
            sys.exit(1)


def reconcile_all() -> None:
    from .ledger.service import reconcile
    from .models import World

    failed = False
    with transaction() as session:
        for world in session.scalars(select(World).order_by(World.id)):
            problems = reconcile(session, world.id)
            failed |= bool(problems)
            print(f"world {world.id}: {'ok' if not problems else ''}", *problems, sep="\n  " if problems else "")
    sys.exit(1 if failed else 0)


def archive(keep_days: int) -> None:
    from .ledger.archive import archive_lines
    from .world.genesis import live_world

    with transaction() as session:
        world = live_world(session)
        if world:
            print(f"moved {archive_lines(session, world.id, keep_days):,} journal lines")


def _dollars(text: str) -> float:
    value = float(text)
    if not (math.isfinite(value) and value > 0):
        raise argparse.ArgumentTypeError("must be a positive amount")
    return value


def main() -> None:
    logging.basicConfig(level=get_settings().log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="chaos", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="bring the database schema up to date")
    commands.add_parser("api", help="serve the REST API and live updates")
    commands.add_parser("worker", help="run the simulation")
    commands.add_parser("reconcile", help="recompute every balance from the journal")
    for name in ("create-world", "simulate"):
        p = commands.add_parser(name)
        p.add_argument("--seed", type=int)
        p.add_argument("--population", type=int)
        if name == "simulate":
            p.add_argument("--days", type=int, required=True)
            p.add_argument("--live", action="store_true", help="advance the paused live world instead of a separate one")
    commands.add_parser("archive", help="move old journal lines to the archive").add_argument("--keep-days", type=int, default=365)
    check = commands.add_parser("ai-check", help="test the CEOs with real AI requests in a separate world, under a spending cap")
    check.add_argument("--days", type=int, default=2, choices=range(1, 8), help="virtual days; the second shows memory at work")
    check.add_argument("--max-cost", type=_dollars, default=3.0, help="US dollars that may be spent at most")
    check.add_argument("--model", help="another model than CHAOS_CEO_MODEL")
    args = parser.parse_args()
    if args.command == "migrate":
        migrate()
    elif args.command == "api":
        import uvicorn

        uvicorn.run("chaos.api.app:app", host="0.0.0.0", port=8000)  # noqa: S104 - container default
    elif args.command == "worker":
        from .worker.main import run_forever

        run_forever()
    elif args.command == "create-world":
        print(f"created world {create(args.seed, args.population)}")
    elif args.command == "simulate":
        simulate(args.days, args.seed, args.population, args.live)
    elif args.command == "reconcile":
        reconcile_all()
    elif args.command == "ai-check":
        from .ai_check import run

        run(args.days, args.max_cost, args.model)
    elif args.command == "archive":
        archive(args.keep_days)


if __name__ == "__main__":
    main()
