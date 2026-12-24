# API and dashboard

## API (`backend/chaos/api`)

Served by `uvicorn chaos.api.app:app`. The full description is generated: `/api/openapi.json`, or `/api/docs` when the API is
opened directly rather than through nginx.

* **Reading is public.** Each request reads one consistent, read-only snapshot of the live world.
* **Money is a decimal string.** Browsers turn it into a number only to display it.
* **Lists page by id.** Pass `next_before` back as `before`. Long day series are thinned to 400 points; `stride` says how many
  days lie between two points, so sampled daily amounts must not be added up. It is
  never a multiple of 7, because taxes and dividends follow a 7-day cycle. Charts say when days are left out.
* **"Last closed day"** is the latest day with an `economy_snapshots` row. The day in progress has no statements yet.
* **Controls change the `worlds` row** and nothing else (`control.py`, contract in `INTERFACES.md`). Each leaves an audit entry.

### The city

`/api/city` and `/api/city/residents` describe the same rows as places and people, for the 3D world: who leases which building,
who works where, today's deliveries, and the purchases of the current hour. The simulation records an employer, not a desk, so
the building someone works in and their shift follow fixed rules in `routes/city.py`. Answers over 2 KB are compressed.

### Administration

`CHAOS_ADMIN_TOKEN` must have at least 12 characters, otherwise every control is refused. The dashboard exchanges it for a
signed, HttpOnly, SameSite=Strict cookie that lasts 12 hours. Scripts send `Authorization: Bearer <token>`. Changing the token
ends every session.

### Limits

All per client address and per API process, so run one API process: 600 reads, 60 changes and 10 sign-in attempts a minute;
20 live connections; 64 KB per request body. At most 16 requests are worked on at once, which keeps the thread pool and the
connection pool from waiting for each other. Set `CHAOS_TRUST_PROXY_HEADERS=true` only behind a proxy that sets
`X-Forwarded-For` itself.

### Live updates

`/api/live` is a WebSocket that says *what* changed (`tick`, `agents`, `world`, `resync`) and never carries figures. Each
client gets merged messages at most four times a second. One that stops reading is disconnected.

## Dashboard (`frontend`)

React, TypeScript, Tailwind, Recharts. Node 22 or later.

```
npm ci
npm run dev      # http://localhost:5173, forwards /api to http://127.0.0.1:8000 (or CHAOS_API_URL)
npm run lint
npm test
npm run build    # into dist/
```

* `src/api/hooks.ts`: every query says how it goes out of date: each virtual `hour`, each closed `day`, or `fixed` until an
  administrator changes something. Live messages refetch what is on screen, at most every 3 seconds. Without a live
  connection the dashboard polls every 15 seconds.
* `src/api/schema.ts` is generated. After changing the API run `python tests/api/test_contract.py` in `backend`, then
  `npm run types` in `frontend`. A backend test fails while the two differ.
* `src/ui`: the building blocks. Colours are tokens in `index.css`; the four chart colours were checked for colour-blind
  separation on the background and are used in fixed order.
* `/world` is the 3D city in `src/world`. Its code is loaded only when the page is opened, so import 3D libraries nowhere
  else. `/world?ceo=ID` and `/world?company=ID` open it on that CEO or company.
* A page shows figures only from the API. When there are none yet, it says so.
