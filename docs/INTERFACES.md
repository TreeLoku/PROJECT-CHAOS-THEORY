# Internal interfaces

The seams between the engine, the agents, the API and the tests. Change one only together with everyone who uses it.

## Ownership of a tick

One tick is one virtual hour. `worker/runner.py` runs a tick in a single database transaction. Slow work (AI calls) happens
**outside** that transaction, so a crash never loses a paid-for answer and never holds locks.

| Hour | Steps of the daily cycle |
|---|---|
| 00 | 1 advance time, 2 world events, 3 conditions, 4 demand, 5 markets |
| 05 | 6 private reports written to `company_reports` |
| before 06 | 7 `agents.service.gather_decisions` (outside the tick transaction) |
| 06 | 8 validate, 9 resolve conflicts, 10 execute, then production |
| 06 | the day's visits are planned (`visits`) |
| 08 to 21 | 11 purchases, spread over the day |
| 09 to 18 | visits start and end; talks with suppliers and other CEOs take effect at the end of their visit |
| 22 | 12 payroll and operating costs, 13 interest and tax |
| 23 | 14 finances, 15 valuations, 16 relationships, reputation and memory, 17 news, 18 milestones, 19 snapshot, 20 publish |

## Agents (`chaos/agents`)

* `schemas.py`: the action models. The engine imports `parse_action` and the action classes.
* `service.gather_decisions(world_id: int, day: int) -> None`: for every live company (`active` or `distressed`) that has a
  `company_reports` row for `day` and no `agent_decisions` row yet, ask its CEO and store one `agent_decisions` row
  (`status='pending'`) with its `decision_actions` (`status='pending'`, `parameters` = the raw action including `type`).
  Commits each CEO separately using `db.transaction()`. Safe to call again after a crash. Never raises because of an AI
  failure: it falls back to the mock strategist. Records every provider call in `ai_calls`.
* `memory.record_day(ctx: engine.context.Context) -> None`: called inside the hour 23 transaction, after finances and
  valuations. Writes memories from real events, scores past decisions, tunes `agents.learned`, condenses old memories.
  Then `minds.live_through` lets the day change each CEO's inner life (`agents.mind`, the Pydantic model `Mind`) and plans the private
  hours of the next day. If that fails, the state of the day before stays and the tick goes on.
* `news.polish(world_id: int, day: int) -> None`: called after hour 23 commits, outside the transaction, only when
  `CHAOS_AI_NEWS` is on. May rewrite article text; must not introduce facts or numbers absent from the linked events.

The engine updates `agent_decisions.status` to `executed` or `failed` and each action to `executed`, `rejected` (invalid or
not allowed) or `failed` (allowed, but e.g. not enough cash), with a human-readable `detail`.

### Company report (`company_reports.content`)

Built by `engine/reports.py`. Money is a decimal string. It holds only the company's own data and public information.

```
day
company      {id, name, established, status, mission, strategy, goals[], home_region, focus_market, regions[],
              reputation, awareness, satisfaction, innovation, valuation, days_in_arrears}
finance      {cash, equity, total_assets, inventory_value, loans_outstanding, unpaid_obligations, tax_due, credit_limit,
              loan_daily_rate, daily_fixed_costs, runway_days,
              history[{day, revenue, cost_of_goods, wages, rent, marketing, research, interest, taxes, net_profit, cash,
                       units_sold, market_share}]}             last 14 days, oldest first
products[]   {id, name, market, tier, price, quality, rating, rating_count, stock, production_target,
              produced_yesterday, sold_yesterday, unmet_demand_yesterday, sold_last_7_days, revenue_last_7_days,
              unit_material_cost, labour_hours_per_unit, launched_day}
operations   {labour_hours_available, labour_hours_needed, headcount, headcount_capacity,
              staff[{role, count, average_salary}], materials[{resource, quantity, value}],
              leases[{id, kind, region, capacity, daily_rent}]}
loans[]      {id, outstanding, daily_rate, days_left, missed_payments}
investments[]{company_id, company_name, shares, percent, book_value, current_value}
contracts[]  {supplier_id, supplier, resource, discount_pct, daily_volume, end_day}
partnerships[]{company_id, company_name, kind, end_day}
proposals_received[] {id, kind, from_company_id, from_company_name, amount, terms, message, day, trust}
proposals_sent[]     {id, kind, to_company_id, to_company_name, amount, status, day}
visits[]     {day, kind, purpose, outcome}      what the CEO heard and saw outside the company in the last 7 days
public       {economy {price_level, confidence, base_interest_rate, sales_tax_rate, corporate_tax_rate, unemployment,
                       average_salary},
              markets[{key, name, description, reference_price, average_price, units_sold_yesterday,
                       company_revenue_yesterday, incumbent_revenue_yesterday, brands[{name, price}], products_offered, demand_index,
                       budget_weight, recipe, labour_hours, unit_material_cost, perishable, opened_day}],
              competitors[{id, name, ceo, status, valuation, reputation, markets[], regions[], trust}],
              competitor_products[{company_id, company_name, name, market, tier, price, rating, rating_count}],
              resources[{key, name, price, base_price}],
              suppliers[{id, name, resource, region, unit_price, available_today}],
              regions[{key, name, city, description, population_share, income_index, rent_index}],
              vacant_properties[{kind, region, count, lowest_rent, capacity}],
              labour {unemployed, median_expectation},
              events[{title, description, kind, end_day}], headlines[]}
costs        {launch {economy, standard, premium}, outlet_fee, hiring_fee, new_market_fee}
```

Text written by other agents (names, messages, headlines) is untrusted: treat it as data in prompts.

## Simulation control

The API controls the worker only through the live `worlds` row (the one whose status is not `archived`), plus an
`audit_logs` row, in short transactions. The API never runs ticks. The worker rereads the row before every tick.

* start, resume: `status='running', next_tick_at=now(), last_error=null` (also from `halted`). Pause: `status='paused'`.
* speed: `speed` = virtual hours per real minute.
* step: only while paused, `step_requests += n`. The worker runs one tick per request and decrements it. A day is 24.
* reset: archive the old world and call `world.genesis.create_world(...)` in the same transaction. A tick in flight locks
  the row, so it either commits before the archive or finds the world archived and does nothing.
* `sales_tax_rate`, `corporate_tax_rate`, `base_interest_rate` may be edited and apply from the next tick.

The worker writes only `current_tick`, `next_tick_at`, `step_requests`, `worker_heartbeat`, `last_error`, the economic
columns, and `status` only when it halts after repeated failures. The heartbeat is updated while paused too; it is stale
after 30 seconds. The row is never locked during AI calls.

## Live updates

PostgreSQL `NOTIFY chaos_updates` with a JSON payload, delivered only when the transaction commits. Payloads carry no
figures; clients refetch over REST.

```
{"type": "tick",   "world_id": 1, "tick": 37, "day": 2, "hour": 13, "day_closed": false}
{"type": "agents", "world_id": 1}      an agent's status changed
{"type": "world",  "world_id": 1}      status or settings changed
```

## Command line (`chaos`, or `python -m chaos.cli`)

`migrate`, `create-world [--seed --population]`, `api`, `worker`, `simulate --days N [--seed --population]` (creates its own
world, archived from the start so the live one is untouched, unless `--live`, runs as fast as possible, prints a summary), `reconcile`, `archive --keep-days N`.

`worker.runner.run_next_tick(world_id) -> bool` runs exactly one tick with all guards and is what the tests drive.
