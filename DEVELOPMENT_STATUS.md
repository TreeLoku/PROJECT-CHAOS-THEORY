# Development status

Last updated: 24 December 2026, version 0.2.0.

**Generation:** 1 to 8 meet their [definition of done](docs/ROADMAP.md) with the offline strategist. 9 (stress testing) meets
it for 100 virtual days; longer runs come next. The part of generation 4 that calls Claude is built and tested against a
stand-in, but **has never run against the real API**, because no key was available.

**Generation 10 (the living 3D world) works and is in use on the main branch**, except for the two measurements named under 10G. Its steps are in [docs/WORLD_3D.md](docs/WORLD_3D.md).

| Step | State |
|---|---|
| 10A Foundation, 10B Buildings and districts | criteria met; covered by tests on cities of 60, 600 and 4,000 residents |
| 10C Characters, 10D Following a CEO | work in the running app: list, panel and link start following; close and cinematic camera |
| 10E Autonomous activities | trips, meetings and their outcomes come from `visits`; vans from booked purchases; mornings, evenings and moods from the CEO's stored inner life |
| 10F Living city | day and night, traffic, smoke, deliveries, purchases and events follow the simulation |
| 10G Optimisation and polish | draw calls (250) and triangles (2.2 million) stay under the limits; memory was level while 5 virtual days ran in 3 minutes. The frame rate has only been seen without a graphics card, and a run of hours is still to do |

| Check of the visits | Result |
|---|---|
| 60 virtual days, seeds 11, 12 and 13 | books reconciled; 10, 12 and 11 companies left; about 1,000 visits each; no decision or visit left open |
| A world of the previous version, upgraded at noon on day 11 and continued for 16 days | books reconciled; visits began the next morning |
| 100 virtual days with visits and inner life | all 7 stress tests pass; 10 active companies, 2 acquired, none bankrupt; books reconciled; median tick 110 ms, slowest 719 ms |
| Worker killed as a meeting ends and at the close of the day | everything booked exactly once |
| Browser, production build, upgraded world | followed one CEO to a planned meeting and one to an evening out; no errors and no requests to other servers |

## Works and is tested

* A world of 12 companies, 600 residents, 5 regions and 10 markets, that runs without a person and survives crashes.
* A closed money supply with double entries that the database itself enforces.
* Products, stock, hiring, wages, research, marketing, suppliers, regions, new markets, loans, taxes and dividends.
* All money in euros. Real companies as established brands (three per market) and suppliers, used by name only; companies, products
  and campaigns cannot use those names.
* Partnerships, stakes, takeovers, insolvency and liquidation.
* 12 CEOs with their own personality, memory and learning; strict checks on everything they answer; spending caps.
* 13 kinds of world events, news from real events, milestones.
* The dashboard's pages with live updates, on desktop and phone; controls behind a token with an audit record.
* Docker setup, automatic checks on every push, and the quality improvement loop.

## Not finished

* Claude as CEO and as news editor with a real key: decision quality, speed and cost are unknown.
* Archiving and backups are commands you run yourself; nothing schedules them.
* No HTTPS or user accounts. The setup is meant for your own computer.
* Windows: Docker Desktop should work, since everything runs in containers, but it has not been tried.

## Known limits

* A founder who sold or lost a company does not start again, so the number of companies can only fall.
* Bankruptcy is rare: companies in trouble usually sell themselves first.
* Unemployment stays low, around 3 to 5%.
* Sales staff are weaker than spending the same money on campaigns.
* In the 100-day runs tick times rose slightly: the last ten days took about a quarter longer than the first ten, partly because
  there are more products. Runs of 1,000 days have not been measured.

## Latest test results

| Check | Result |
|---|---|
| Backend tests (GitHub) | 389 passed |
| Dashboard tests, lint and build | passed |
| Docker: build, start, run, kill the worker, reconcile | passed |
| 100 virtual days, 600 residents, seed 20260101 | passed; books reconciled every day; 248 s; median tick 74 ms, slowest 478 ms |
| 60 virtual days with brands, seeds 11, 12 and 13 | books reconciled; 10, 12 and 12 companies left; unemployment 3 to 5% |
| Improvement loop, 2 rounds | kept a rounding fix in production and new tests for corporate tax; both reviewed before merging |
| Independent review of engine, ledger and worker | 12 findings, all fixed, with tests for the economic and loop findings |

## Next

1. Run a week with Claude as CEO and look at decisions and cost.
2. Decide what happens to founders after a sale or bankruptcy.
3. 1,000 virtual days, with scheduled archiving and backups.
