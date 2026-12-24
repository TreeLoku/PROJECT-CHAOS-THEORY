# The 3D world

`/world` shows the running simulation as a city you can fly over and walk through. It is a part of the dashboard, not a second
application: same API, same live connection, same session. The simulation is the only source of truth. The page never writes to it, apart
from the pause, speed and step controls an administrator already has.

## What is real and what is scenery

| On screen | Source |
|---|---|
| Studios, workshops, factories, shops | rows of `properties`; name, colour, lights and stock come from the company that leases them |
| "Closed" on a building | the last company that left it (`last_company`) |
| Flags and size of signs at a head office | value of the company: from €15,000, €30,000 and €60,000 |
| Arcade in every district | the established brands that sell there; names only, no logos |
| Delivery vans | booked purchases of materials, one van per supplier and buyer, in the hour of the booking |
| Smoke above a factory | its company produced something today |
| CEOs, their trips and residents with a name | `visits`, jobs, shifts and purchases; see `frontend/src/world/people` |
| Shoppers | booked purchases. Somebody who bought in several shops in one hour is seen in the shop where they spent most, so not every purchase is acted out. |
| Clock, daylight, clock on the city hall | the tick, with the time until the next one filled in |
| **Scenery:** other cars, trees, boats, walkers without a name | nothing in the books; cannot be selected. The number of cars follows how many residents are on their way to or from work. |

The page does not show house moves, population growth or founders who start again, because the simulation does not have them.

## How it works

1. `GET /api/city` and `GET /api/city/residents` give one snapshot per virtual hour: who is where, why and when, in places
   (`property:12`, `arcade:3`, `bank`, `home:40`). The backend knows no coordinates.
2. `layout/plan.ts` turns those places into streets, blocks and addresses. It is a pure function of the regions, properties, suppliers and
   residents, so every browser and every reload draws the same city. The names of the types are in `contract.ts`.
3. `layout/navigation.ts` finds the way over pavements and crossings, and over the correct side of the road for vehicles. Trips of more than
   120 m go by car.
4. `clock.ts` fills the time between two ticks. Hour N on the screen is what the worker booked in tick N, so the picture never runs ahead
   of the books. At 15 hours a minute and faster, several hours arrive at once; the page plays them evenly, a little behind the books.
   Pause, speed and step follow the simulation.
5. `city/` draws: one mesh per block with colours in its corners, instances for everything that repeats, one sheet with all the lettering, and a sky that lights
   the scene. `camera/` moves the view, `ui/` is the interface over it, `people/` holds the characters.

Three.js is in its own file that is loaded only on `/world`; the other pages do not download it.

`window.__novara` gives tests read-only answers: clock, camera, selection, places, people and drawing cost. In development,
`/world?hour=317.5&cam=x,z,distance,turn,tilt` freezes the time and the view.

## Generations

| # | Generation | Acceptance criteria |
|---|---|---|
| 10A | Foundation | The page opens from the menu, on a world of 60 to 4,000 residents. Every property, supplier, bank, hall and home has one address, no two buildings overlap, every address can be reached on foot and by car. The clock matches the simulation while running, paused, stepped and after a change of speed. All existing pages and tests are unchanged. |
| 10B | Buildings and districts | Five recognisable districts. A leased, an empty and a closed building look different, and change within one virtual hour of the books. Every building can be selected and shows figures equal to the API. |
| 10C | Characters | Twelve CEOs who can be told apart by silhouette, clothes and movement. Residents have a home, a job and a shift that match the database. |
| 10D | Following a CEO | Follow from the list, the panel, the scene and `/world?ceo=ID`; close and cinematic camera; stop returns to the city. The panel agrees with what the CEO is doing. |
| 10E | Autonomous activities | Every trip of a CEO comes from a row in `visits`, and starts and ends at its hour. Purchases and deliveries on screen exist in the ledger. |
| 10F | Living city | Day and night, commuting, traffic, sales, deliveries and events follow the simulated hour. Search, minimap, districts, population, employment and events are in the interface. |
| 10G | Optimisation and polish | At most 300 draw calls and 2.5 million triangles in any view of a city of 600. Memory is flat over a long run and after leaving and reopening the page, measured on the production build (React keeps old pages in memory during development). The low quality setting works on a machine without a fast graphics card. |

Which criteria are met is in [DEVELOPMENT_STATUS.md](../DEVELOPMENT_STATUS.md).

## Tests

`npm test` in `frontend/` covers the plan, the ways, the clock, tenants, deliveries, traffic, the walking camera and the interface. The backend tests
cover the API and visits. What the scene looks like is checked with screenshots of a running world.
