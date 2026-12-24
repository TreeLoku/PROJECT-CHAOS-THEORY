"""The daily cycle: which steps run at which virtual hour, in a fixed, documented order (docs/ARCHITECTURE.md)."""

import json

from sqlalchemy import text

from ..agents import memory
from ..models import World
from . import actions, chronicle, closing, economy, production, reports, shopping, statements
from .context import Context

DECISION_HOUR = 6
CLOSE_HOUR = 23
STEPS = {
    0: "1 advance time; 2 world events; 3 conditions; 4 consumer demand; 5 markets",
    5: "6 company reports",
    6: "7 decisions collected; 8 validate; 9 resolve conflicts; 10 execute and produce",
    **{hour: "11 customer purchases, CEO visits" for hour in range(8, 22)},
    22: "12 salaries and operating costs; 13 interest and tax",
    23: "14 finances; 15 valuations; 16 relationships, reputation and memory; 17 news; 18 milestones; 19 snapshot; 20 publish",
}


def steps_for(hour: int) -> str:
    return STEPS.get(hour, "1 advance time")


def run_tick(session, world: World, tick: int) -> None:
    """Everything that happens in one virtual hour. The caller owns the transaction."""
    ctx = Context(session, world, tick)
    world.current_tick = tick  # step 1
    if ctx.hour == 0:
        economy.generate_world_events(ctx)
        economy.update_conditions(ctx)
        economy.calculate_demand(ctx)
        economy.update_markets(ctx)
        production.review_contracts(ctx)
    elif ctx.hour == DECISION_HOUR - 1:
        reports.write_reports(ctx)
    elif ctx.hour == DECISION_HOUR:
        actions.carry_out_decisions(ctx)
        production.run_production(ctx)
    elif 8 <= ctx.hour < 22:
        shopping.process_purchases(ctx)
        actions.hold_meetings(ctx)
    elif ctx.hour == 22:
        closing.close_operating_costs(ctx)
        closing.close_interest_and_tax(ctx)
    elif ctx.hour == CLOSE_HOUR:
        statements.close_markets(ctx)
        finances = statements.close_finances(ctx)
        statements.update_standing(ctx)
        chronicle.publish_news(ctx, finances)
        chronicle.record_milestones(ctx, finances)
        session.flush()
        memory.record_day(ctx)  # belongs to step 16, but comes after 18 so that CEOs remember today's milestones
        session.flush()
        statements.record_snapshot(ctx, finances)
    ctx.flush()
    session.flush()
    publish(session, {"type": "tick", "world_id": world.id, "tick": tick, "day": ctx.day, "hour": ctx.hour, "day_closed": ctx.hour == CLOSE_HOUR})


def publish(session, payload: dict) -> None:
    """Step 20. PostgreSQL delivers the notification only if the transaction commits."""
    session.execute(text("select pg_notify('chaos_updates', :payload)"), {"payload": json.dumps(payload)})
