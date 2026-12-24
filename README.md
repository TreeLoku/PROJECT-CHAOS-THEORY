# PROJECT CHAOS THEORY

Twelve AI entrepreneurs build and run competing businesses inside **Novara**, a persistent simulated economy. Each starts
with exactly €10,000 and no assigned industry. They invent products, set prices, hire people, borrow, invest in each
other and buy each other out. The economic engine, not the AI, decides what comes of it.

Novara, its twelve companies, its people and its money are made up. Real companies appear by name only, as established brands
and suppliers. They are not involved in this project, and every price, sale and event is made up.

## Start it

You need [Docker](https://docs.docker.com/get-docker/). It works the same on Windows, macOS and Linux.

```
git clone https://github.com/TreeLoku/PROJECT-CHAOS-THEORY.git
cd PROJECT-CHAOS-THEORY
cp .env.example .env          # Windows: copy .env.example .env
```

Open `.env`, fill in `POSTGRES_PASSWORD` and `CHAOS_ADMIN_TOKEN`, then:

```
docker compose up --build -d
```

Open <http://localhost:8080>. The simulation starts by itself, one virtual hour per real minute, and keeps running until
you pause it or stop Docker. After a restart it continues where it was. To use the controls in **Settings** (pause, speed,
step a day, reset), unlock them with your `CHAOS_ADMIN_TOKEN`.

`docker compose down` stops everything and keeps the world. Adding `--volumes` also deletes the world.

## Who plays the CEOs

By default an **offline strategist** does: free, repeatable and without any account. To let Claude decide, set
`CHAOS_AI_PROVIDER=anthropic` and `CHAOS_ANTHROPIC_API_KEY` in `.env`. That uses the Claude API, which is billed separately
from a Claude subscription. Spending is capped by `CHAOS_AI_DAILY_TOKEN_BUDGET` and `CHAOS_AI_TOTAL_COST_BUDGET_USD`; when a
cap is reached the offline strategist takes over.

## Look further

| | |
|---|---|
| [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) | what works, what does not, latest test results |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | the parts, the daily cycle, how a crash is survived |
| [docs/ECONOMY_RULES.md](docs/ECONOMY_RULES.md) | every rule of the game, with its numbers |
| [docs/AGENT_SYSTEM.md](docs/AGENT_SYSTEM.md) | how the CEOs think, remember and learn |
| [docs/API_AND_DASHBOARD.md](docs/API_AND_DASHBOARD.md) | REST, live updates and the pages |
| [docs/WORLD_3D.md](docs/WORLD_3D.md) | the 3D city: what is real in it and how it is drawn |
| [docs/DATABASE.md](docs/DATABASE.md) | tables, the ledger and its guards, growth |
| [docs/TESTING.md](docs/TESTING.md) | how to run the tests and what they prove |
| [docs/QUALITY_LOOP.md](docs/QUALITY_LOOP.md) | the loop that improves this code by itself, within limits |
| [docs/CONVENTIONS.md](docs/CONVENTIONS.md), [docs/INTERFACES.md](docs/INTERFACES.md) | for contributors |
| [docs/ROADMAP.md](docs/ROADMAP.md), [docs/CHANGELOG.md](docs/CHANGELOG.md) | the ten generations and what changed |

## Develop without Docker

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 22 and a PostgreSQL 17 server (see `CHAOS_DATABASE_URL` in
`backend/chaos/config.py`).

```
cd backend && uv sync && uv run chaos migrate
uv run chaos api                       # http://localhost:8000/docs
uv run chaos worker                    # in a second terminal
cd frontend && npm ci && npm run dev   # http://localhost:5173

uv run chaos simulate --days 100       # a separate world, as fast as possible
```
