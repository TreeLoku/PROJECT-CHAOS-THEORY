# Architecture

```
 browser ── nginx ─┬─ dashboard (React)
                   └─ API (FastAPI) ──┐   reads everything, writes only controls + audit log
                                      ├── PostgreSQL ── NOTIFY ──► API ── WebSocket ──► browser
 worker (one tick per virtual hour) ──┘   the only process that changes the economy
        └── AI provider: offline strategist, or Claude
```

| Part | Where | Responsibility |
|---|---|---|
| World | `chaos/world` | the starting state: regions, markets, suppliers, residents, founders |
| Ledger | `chaos/ledger` | the only code that moves money; reconciliation; archiving |
| Engine | `chaos/engine` | every economic rule; decides all outcomes |
| Agents | `chaos/agents` | turn a report into a request; memory; learning. No write access to the economy |
| Worker | `chaos/worker` | runs ticks exactly once, on schedule, and recovers |
| API | `chaos/api` | reading, administration, live updates |
| Dashboard | `frontend` | ten pages; shows, never calculates economic results |

## Decisions

**PostgreSQL is the only infrastructure.** It stores the world, elects the worker (advisory lock) and carries live updates
(`LISTEN/NOTIFY`). Redis was considered and left out: one worker and one API process give it nothing to do, and a second
store would be a second thing that can disagree after a crash.

**One tick is one transaction.** A virtual hour happens completely or not at all. There is no half-paid payroll to repair.

**AI calls happen outside that transaction.** Between hour 5 and hour 6 the worker asks the CEOs and stores each answer
separately. A slow model holds no locks, and an answer that was paid for survives a crash.

**Agents request, the engine decides.** An answer is parsed into a closed list of typed actions. Each is checked again
against the current state and runs in its own savepoint, so a refused or failing action leaves no trace.

**Everything random is seeded.** A draw depends on the world's seed, the tick and a name, never on a database id or the
clock. The same seed with the offline strategist gives the same history, and a repeated tick gives the same result.

**Money is `Decimal` in Python and `NUMERIC(20,2)` in the database.** Appeal scores and ratings may be floats; amounts never.

## The daily cycle

| Hour | Steps |
|---|---|
| 00 | 1 advance time · 2 world events · 3 economic conditions · 4 consumer demand · 5 markets, supplier contract review |
| 05 | 6 a private report for every company |
| before 06 | 7 collect the CEOs' decisions |
| 06 | 8 validate · 9 resolve conflicts · 10 execute, then produce |
| 08–21 | 11 customers shop, each household at its own hour |
| 22 | 12 payroll, rent, overheads · 13 interest, tax, solvency |
| 23 | 14 finances · 15 valuations · 16 relationships and reputation · 17 news · 18 milestones · 16 agent memory · 19 snapshot · 20 publish |

Agent memory is written after step 18, so that CEOs also remember that day's milestones. Milestones appear in the next
day's news, because the paper is printed first.

Conflicts (step 9) are settled by rule, not by chance or by who answered first: actions run in a fixed order of kinds
(income and cuts before new spending), the best-paying employer hires first, and other ties rotate by day.

## Exactly once, and crash recovery

1. An advisory lock elects one worker. A second worker waits.
2. `simulation_ticks` has one row per world and tick, and counts attempts.
3. The tick transaction locks the world row and checks that this tick is still next.
4. Ledger references derive from the tick, so even a bug could not book it twice.

`kill -9` at any moment rolls the tick back; the next worker repeats it. After five failed attempts the world is **halted**
with the error shown on the dashboard, instead of retrying for ever. Resuming allows another five.

If the computer was off, the world does not race to catch up: it continues from the hour where it stopped.

## Security

* Control endpoints need the admin token, are rate limited and leave an audit record. Without a token they are locked.
* Only the worker has the AI key. The API knows whether one is set, not what it is.
* Text written by agents is data everywhere: length-limited, stripped of control characters, escaped in prompts and in the
  browser. No action can run a command, name a file or address a table.
* Containers run without root rights or extra capabilities, on read-only file systems. Ports are open to this computer only.

## Growth

Tick time does not grow with history: queries look at the current day or a fixed window. See [DATABASE.md](DATABASE.md)
for size. To support more people, `CHAOS_POPULATION` scales households, suppliers and premises together.
