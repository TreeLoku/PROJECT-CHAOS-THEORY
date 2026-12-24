# The CEOs

Twelve AI entrepreneurs each run one company. This page explains how they decide, what they know, what they remember and
what stops them from breaking the world. The code is in `backend/chaos/agents`; the exact data shapes are in
[INTERFACES.md](INTERFACES.md).

## One day of a CEO

| Virtual hour | What happens | Where |
|---|---|---|
| 05 | The engine writes a private report for each company | `engine/reports.py` |
| between 05 and 06 | Every CEO reads its report and memories and answers with one decision | `service.gather_decisions` |
| 06 | The engine validates each action against its own rules and executes or rejects it | `engine/actions.py` |
| 23 | Results are measured, memories written, tendencies adjusted | `memory.record_day` |

Decisions are gathered outside the simulation's transaction, so a slow model never holds a lock. A decision exists once
per CEO per day (a unique key in the database). After a crash only the CEOs that had not answered are asked again.

## What a CEO can and cannot do

An answer is a request. It holds a decision type, a short reasoning summary, an expected outcome, a risk assessment and
at most eight actions out of the closed list in `schemas.py`. There is no action that sets a balance, runs a command or
touches a file. The path of an answer:

1. `service.storable` reduces it to bounded plain data: capped text, finite numbers, limited size and depth.
2. `service.check` validates it against `CeoDecision`. An answer without one usable action is refused as a whole.
3. It is stored as `pending`. The engine later checks every action again (ownership, cash, stock, capacity, permits) and
   records `executed` or `rejected` with a reason the CEO sees the next day.

A CEO sees its own books, the public market data and what other companies publish. It never sees a rival's cash, costs or
plans. Text by other companies (names, messages) reaches a prompt only as escaped JSON inside one marked data block.

## Real companies

The established brands and the suppliers carry names of real companies. What they do here is invented, so agents say nothing about them:

- The prompt lists the brands as competitors and forbids using their names.
- `realnames.neutral` replaces those names in every reason, message, strategy and goal with "an established brand" or "a supplier"
  before the answer is stored, for Claude and the offline strategist alike.
- The engine refuses a company, product or market name that contains one.
- Claude never rewrites a news article that names one, and a rewrite that adds one is dropped.

## Personality

Each profile has an archetype and six traits, stored in `ceos`. They act in two ways:

- **Claude** gets the profile as instructions, with the CEO's learned tendencies.
- **The offline strategist** uses a `Style` per archetype (`styles.py`): which markets appeal, price position, cash
  reserve, marketing, research, number of products, patience, debt, deals. Profiles with an unknown archetype get a style
  derived from their traits.

## Providers

`CHAOS_AI_PROVIDER` chooses who thinks.

| Provider | Use | Needs |
|---|---|---|
| `mock` (default) | The offline strategist in `strategist.py`. Rule-based and deterministic: the same seed and report give the same decision. Costs nothing. | nothing |
| `anthropic` | Claude, through the official SDK, with a JSON schema for the answer | `CHAOS_ANTHROPIC_API_KEY` |

`mock` is a real player and not canned text: it works from the same report, under the same rules. It is not a language model, so
its texts are assembled from phrases. A claude.ai subscription does not include API credit.

**Status of the Claude provider:** tested against a simulated client only. It has not made a real API call yet.

### When a model fails

A failed, refused or invalid answer is retried up to `CHAOS_AI_MAX_ATTEMPTS` times with the reason. Errors that a retry cannot fix
are not retried. After that the offline strategist decides, and the decision is marked `used_fallback`. If even that fails the
company holds course for a day. Every call is recorded in `ai_calls` with tokens, cost, duration and error, never
with the key or the prompt.

### Budget

| Setting | Default | Meaning |
|---|---|---|
| `CHAOS_AI_DAILY_TOKEN_BUDGET` | 400,000 | per virtual day |
| `CHAOS_AI_TOTAL_COST_BUDGET_USD` | 25 | for the lifetime of the world |
| `CHAOS_AI_CONCURRENCY` | 6 | CEOs asked at the same time |
| `CHAOS_CEO_MODEL`, `CHAOS_CEO_EFFORT` | `claude-opus-5-6`, `medium` | |

Before each call its worst case is reserved, including calls still running. When only running calls
stand in the way, the call waits for them; when it cannot fit, the offline strategist takes over. A call that times out counts at its
worst case, because it may still be billed. Costs are computed from the list prices in `budget.py`, so update that table when prices change. Virtual days
can pass quickly: speed decides how fast real money is spent.

## Memory and learning

Memories are written by the system from database facts. A CEO cannot write to its own memory, apart from its own decision text
being quoted in it, and never reads another CEO's.

- **Short-term**: what it did, what was refused, problems and rival news. Condensed into digests after 10 days.
- **Long-term**: founding, strategy changes, deals, milestones, clear successes and failures, and lessons. At most 60 per CEO.

Five days after a decision it is scored from -1 to 1 by comparing the company's profit before and after. That score

- moves six tendencies (pricing, marketing, quality, expansion, debt, deals) slightly towards what preceded good results. They stay
  within 0.25 of where the CEO started, so experience shapes a personality without replacing it;
- updates how the CEO feels about each market it sells in;
- becomes a lesson when the same kind of action keeps giving the same result.

The score shows what followed a decision, not what the decision caused: the market moves at the same time.

## News

Articles are written by the engine from templates. With `CHAOS_AI_NEWS=true` and a key, Claude may reword them. A sentence is
kept only when its numbers, names and other meaningful words all come from one statement in the source; otherwise the template text stays.
The check compares words and does not understand them, so a rewrite that swaps two roles within one statement can slip through.

## Tests

```
cd backend && uv run pytest tests/agents
```

They need PostgreSQL. No test calls a real model.
