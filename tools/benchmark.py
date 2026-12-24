"""A short, repeatable simulation for tools/quality_loop.py. Prints `seconds <n>` and fails if the books do not balance.

Run inside backend/ with CHAOS_DATABASE_URL set to a server on which a database may be created and dropped."""

import os
import secrets
import sys
import time

from sqlalchemy import create_engine, make_url, text

DAYS, ROUNDS, POPULATION = 6, 2, 300


def main() -> int:
    server = make_url(os.environ["CHAOS_DATABASE_URL"])
    name = f"novara_benchmark_{secrets.token_hex(4)}"
    admin = create_engine(server, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"create database {name}"))
    os.environ["CHAOS_DATABASE_URL"] = server.set(database=name).render_as_string(hide_password=False)
    os.environ["CHAOS_AI_PROVIDER"] = "mock"
    try:
        from chaos import cli, db
        from chaos.ledger.service import reconcile
        from chaos.worker.runner import run_next_tick
        from chaos.world.genesis import create_world

        cli.migrate()
        best = float("inf")
        for number in range(ROUNDS):  # the best of two rounds, because other programs also use this computer
            with db.transaction() as session:
                world = create_world(session, name=f"Benchmark {number}", seed=1, population=POPULATION)
                world.status = "archived"
                world_id = world.id
            started = time.perf_counter()
            for _ in range(DAYS * 24):
                if not run_next_tick(world_id, allow_archived=True):
                    return 1
            best = min(best, time.perf_counter() - started)
            with db.transaction() as session:
                if problems := reconcile(session, world_id):
                    print(*problems[:5], sep="\n")
                    return 1
        db.get_engine().dispose()
        print(f"seconds {best:.3f}")
        return 0
    finally:
        with admin.connect() as connection:
            connection.execute(text(f"drop database if exists {name} with (force)"))


if __name__ == "__main__":
    sys.exit(main())
