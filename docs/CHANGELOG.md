# Changelog

## Unreleased: the living world

**Added**
* CEOs have a day: every decision that needs a talk or a trip becomes a visit with a place, a time and a recorded outcome.
* A new decision, `visit_business`: look around at a rival, or get to know its CEO. Each CEO does so in their own way, remembers it and uses what they saw.
* A 3D city on `/world`: the simulation's own buildings, companies, deliveries and clock, to fly over and walk through.
* The CEOs have an inner life, still without any AI model: needs, moods, feelings about each other, goals of several days that they
  learn from, and private time. It changes how they do business, and shows on their page and in the 3D city. Migration 0007.

**Changed**
* Supplier contracts and offers to other companies take effect at the end of the meeting, no longer at 06.
* Existing worlds continue; they start visiting on their next morning.

**Fixed**
* A company that leased a place could, in that same hour, hire as if it had leased it twice.

## 0.2.0: euros and real companies

**Changed**
* All money is in euros.
* Real companies are the established brands and the suppliers, clearly marked as a backdrop. The twelve CEOs and their
  companies stay invented.
* The dashboard says on every page that Novara is a simulation.

**Fixed**
* Economy products could lose a unit to rounding although the materials were bought.

## 0.1.0: the first world

**Added**
* Novara: 5 regions, 10 markets, 6 resources, 11 suppliers, 600 residents, incumbents, a government and a bank.
* A double-entry ledger guarded by the database, with reconciliation and archiving.
* The daily cycle in 20 steps, and a worker that runs every hour exactly once.
* 12 CEOs with personalities, memory and learning, played by Claude or by an offline strategist.
* Products, stock, hiring, research, marketing, regions, suppliers, loans, dividends, partnerships, stakes, takeovers and
  liquidation.
* Thirteen kinds of world events, news from real events, and milestones.
* A dashboard with ten live pages, a REST API and WebSocket updates.
* Docker setup, automatic checks, a 100-day stress test and the quality improvement loop.

**Fixed while testing**
* Investing in each other raised two companies' credit limits and let them pay out founding capital.
* Many small research budgets beat one large one.
* A supplier discount could be had for a promise that was never kept.
* Failures while collecting decisions were retried for ever and left no trace.
* Milestones never reached the news or the CEOs' memories.
