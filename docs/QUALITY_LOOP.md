# The quality improvement loop

`tools/quality_loop.py` lets an AI agent improve this code by itself, inside limits. It is a development tool and has nothing
to do with the CEOs: those can never touch code.

```
python3 tools/quality_loop.py audit                          # measure only
python3 tools/quality_loop.py run                            # up to 5 improvements; you approve each one
python3 tools/quality_loop.py run --approve auto             # unattended
python3 tools/quality_loop.py stop                           # from another terminal: stop now
python3 tools/quality_loop.py rollback <commit> --run <id>   # undo one kept improvement
```

It needs git, uv, Docker (for a throwaway test database) and, for `run`, a signed-in
[Claude Code](https://code.claude.com/docs) CLI.

## One iteration

1. **Inspect and analyse.** An agent that can only read looks at the code, the latest checks and earlier attempts. The focus
   rotates: correctness, tests, performance, architecture, security.
2. **Propose.** One small change: the problem, the plan and the test that proves it.
3. **Approve.** You, or `--approve auto`.
4. **Change.** A second agent can also edit files. Neither can run commands.
5. **Check.** Lint, types, all tests, the dashboard's tests and build, and a benchmark that also reconciles the books.
6. **Compare** with the version before it.
7. **Keep or roll back.** Kept changes are committed to the branch `quality/<id>`. Everything else is undone.
8. **Record** the outcome in `quality/runs/history.jsonl`. The next proposal takes it into account.

## Limits

| | Default | |
|---|---|---|
| Iterations | 5 | `--max-iterations` |
| Time | 60 minutes, also ends a running command | `--max-minutes` |
| Cost | 5 USD for all agent calls together | `--max-cost-usd` |
| Failures in a row | 3 | `--max-failures` |
| Size of a change | 400 lines | `--max-changed-lines` |
| Slowdown | 25% on the benchmark | |

A change is rolled back when a check fails, a test disappears or stops passing, it touches a protected path (migrations,
the ledger, test foundations, dependencies, Docker, CI, this loop) files change while the checks run, or it
exceeds a limit. Everything outside git is removed before and after each attempt, installed packages included.

## What it cannot do

* **Merge or push.** You review the branch and decide.
* **Reach your world.** It works in its own worktree and database container. A server named with `--test-server` is refused
  if the application could be using it (`CHAOS_DATABASE_URL`, a `.env` file or the default on port 5432). Secrets are removed from the environment of everything it starts.
* **Run twice at once**, or go on after `stop`.

One risk remains: the checks execute code the agent wrote, with your user's rights. For unattended runs use a separate
machine or container.
