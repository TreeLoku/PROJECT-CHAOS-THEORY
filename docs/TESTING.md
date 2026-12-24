# Testing

The tests use a real PostgreSQL 17. Every test gets its own database, cloned from a migrated template, and only databases
named `novara_test_<pid>_*` are ever dropped. The server comes from `CHAOS_TEST_DATABASE_URL` (default
`postgresql+psycopg://chaos:chaos@localhost:5432/postgres`); its role must be allowed to create databases.

```
docker run -d --name novara-test-db -e POSTGRES_USER=chaos -e POSTGRES_PASSWORD=chaos -p 5432:5432 postgres:17-alpine
cd backend
uv sync
uv run pytest                                 # everything except the long runs
uv run --with pytest-xdist pytest -n 4        # the same, in parallel
uv run pytest -m stress -s                    # long runs, including 100 virtual days
cd .. && python3 docker/smoke_test.py          # builds and starts the whole system, then checks it from outside
```

| Where | What it proves |
|---|---|
| `tests/integration/test_schema.py` | migrations match the models, can be undone, and never store money as a float |
| `tests/integration/test_ledger.py` | no money is created or destroyed, even when writing to the database directly |
| `tests/integration/test_genesis.py` | twelve founders, 10,000 NCR each, and the same seed gives the same world |
| `tests/integration/test_market.py` | nothing is sold that was not made, and shopping conserves money |
| `tests/integration/test_engine_rules.py` | ownership, deals, credit, bankruptcy and retention cannot be bent |
| `tests/integration/test_recovery.py` | `kill -9` at random moments, competing workers, no missing or repeated ticks |
| `tests/integration/test_reckless_ceos.py` | twelve CEOs pressing every button cannot break the world |
| `tests/security/` | hostile CEO output and hostile visitors |
| `tests/stress/test_hundred_days.py` | 100 days, reconciled and checked for impossible states every day |

`tests/invariants.py` checks the world with plain SQL, independently of the engine. `tests/reckless_ceo.py` replaces the
CEOs with a seeded source of valid, greedy, broken and hostile actions.

The stress run writes `backend/quality/runs/stress.json`. `STRESS_DAYS`, `STRESS_POPULATION`, `STRESS_SEED` and
`STRESS_REPORT` change the scenario.

On GitHub, every push runs lint, type checks, all fast tests, a dependency audit and the Docker smoke test. The long runs
happen nightly on the default branch and can be started by hand.
