# Conventions

**Economy**
* Only `Ledger.post` moves money. Amounts are `Decimal`, rounded with `money()`, split with `allocate()`.
* Everything random uses `ctx.rng("purpose", name)`. No clock, no database id, no global `random`.
* Agents never call engine functions; they return actions. A new action needs a schema, a handler, a priority and a test.
* A rule and its number change together with `docs/ECONOMY_RULES.md`.

**Code**
* Python 3.12+, typed. `ruff check .` and `mypy chaos` must be clean. Lines up to 150 characters.
* Short functions named after what happens in the economy. A comment says why, not what.
* The dashboard's types are generated from the API ([API_AND_DASHBOARD.md](API_AND_DASHBOARD.md)); never write them by hand.
* A schema change is a new migration. Never edit one that is on `main`.

**Work**
* One branch per subject, one owner per folder. Merge into `main` through a pull request with every check passing.
* A bug fix starts with a test that fails.
* Nothing is called finished in `DEVELOPMENT_STATUS.md` unless it works and is tested.

**Real companies**
* Real names come only from `chaos/world/catalog.py`. Never add a company that a contributor works for or is connected with.
* Novara runs on its own computer: Docker publishes ports on `127.0.0.1` only, and nothing calls an outside service unless a
  Claude API key is set.
