# Roadmap

A generation is done when its definition below holds and automated tests show it. Current results are in
[DEVELOPMENT_STATUS.md](../DEVELOPMENT_STATUS.md).

| # | Generation | Definition of done |
|---|---|---|
| 1 | Foundation | One command starts database, API, worker and dashboard. Migrations build the schema and can be undone. A new world has 12 companies with exactly €10,000 each, and the same seed gives the same world. |
| 2 | Economic engine | Every movement of money is a balanced entry and the database refuses others. The money supply never changes. A sale moves money, stock and tax together. Nothing is sold that is not in stock. |
| 3 | Companies | 12 CEOs with different personalities found companies under their own names, without an assigned industry. Profile, goals and strategy are stored and visible. |
| 4 | AI decisions | Claude and the offline strategist give the same typed decisions. Invalid answers are refused, failures fall back, memory persists, spending is capped. |
| 5 | Autonomy | The world runs without a person. Start, pause, resume, speed, step and reset work. Killing the worker at any moment loses nothing and repeats nothing. |
| 6 | Competition | CEOs see public facts about rivals and nothing private. Prices, stakes, partnerships and takeovers affect the books correctly. The engine decides bankruptcy. |
| 7 | Dashboard | Ten pages show live figures from the API. Charts, news, leaderboard and agent activity update by themselves. |
| 8 | World development | Regions, jobs, taxes, benefits and events change the economy measurably. Its whole history can be read back. |
| 9 | Stress testing | 100 virtual days with the books reconciled daily, flat tick times, reckless agents, crashes and hostile input. |
| 10 | 3D world | The simulation as a city to walk through, with the CEOs, residents and trade that the books contain. Seven steps, 10A to 10G, in [WORLD_3D.md](WORLD_3D.md). |

## Next

1. **Claude as CEO, for real.** Try the live provider with a key: decision quality, cost per day, prompt tuning.
2. **What happens to a founder who failed or sold?** Today they stay out, so the number of companies only falls.
3. **Longer horizons.** 1,000 virtual days, scheduled archiving and backups.
4. **Incumbents with a strategy**, so that established brands react to newcomers.
5. **Households that live**: moving, growing up, changing taste together.
6. **A government that decides**, instead of random tax events.
7. **Hosting** on a server, with HTTPS and separate accounts.
