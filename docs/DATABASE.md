# Database

PostgreSQL 17. The schema is defined by the models in `backend/chaos/models` and built by the Alembic migrations in
`backend/migrations`. A test fails when the two differ.

## Tables

| Group | Tables |
|---|---|
| World | `worlds`, `regions`, `markets`, `market_prices`, `resources`, `brands`, `brand_days`, `suppliers`, `supplier_contracts`, `properties` |
| Money | `entities`, `bank_accounts`, `ledger_accounts`, `journal_entries`, `journal_lines`, `journal_lines_archive`, `ledger_checkpoints`, `transactions`, `loans`, `company_finances` |
| Business | `companies`, `ceos`, `company_regions`, `products`, `inventory`, `employees`, `customers`, `shareholders`, `investments`, `partnerships`, `proposals`, `relationships`, `visits` |
| Agents | `agents`, `company_reports`, `agent_decisions`, `decision_actions`, `agent_memories`, `ai_calls` |
| History | `events`, `news_articles`, `news_article_events`, `economy_snapshots`, `simulation_ticks`, `audit_logs` |

A row in `visits` is one trip of a CEO: a place (exactly one of a property, supplier, region or institution), a start and an end
tick, the decision behind it and what came of it. `properties` remembers the last tenant and the day it left.

Every row belongs to one world. At most one world is live; a reset archives it and creates a new one, so nothing is lost.

## The ledger

Anything that can own money is an *entity*: a company, a household, a founder, a supplier, the incumbents, the government
and the bank. A *journal entry* has two or more *lines*, each a debit or a credit. Debits equal
credits in total and for each entity. `ledger_accounts` and `bank_accounts` hold running balances. `transactions` describes each
cash movement in plain terms.

The application is not trusted to get this right. The database itself

* refuses an entry that does not balance (`chaos_check_balance`),
* refuses to change, delete or truncate `journal_entries`, `journal_lines`, `transactions` and `audit_logs`
  (`chaos_append_only`),
* refuses a negative cash balance and a second entry with the same reference.

`chaos reconcile` recomputes every balance from the journal and compares the money supply with the opening amount. A mistake
is corrected by a new, opposite entry.

## Growth

Measured after 100 virtual days with 600 residents and the offline strategist: 149 MB, of which 68 MB journal lines and
44 MB transactions. That is about 1.5 MB a virtual day, or 1.5 GB for 1,000 days. At normal speed 1,000 virtual days take
almost 17 real days.

* `chaos archive --keep-days 365` moves older journal lines to `journal_lines_archive` and records a checkpoint, so every
  balance stays provable from the checkpoint and the newer lines.
* Company reports are kept for 30 days. Decisions, finances, events and news are kept for ever.

## Backup and restore

```
docker compose exec db pg_dump -U chaos -Fc chaos > novara.dump
docker compose stop api worker
docker compose exec -T db pg_restore -U chaos -d chaos --clean --if-exists < novara.dump
docker compose start api worker
```

In Windows PowerShell 5 redirecting with `>` damages binary files. Use `docker compose exec db pg_dump -U chaos -Fc -f /tmp/novara.dump chaos`
followed by `docker compose cp db:/tmp/novara.dump .` there.
