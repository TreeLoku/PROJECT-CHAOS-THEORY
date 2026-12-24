"""Helpers for engine tests: a context positioned at any hour, and a company that is ready to trade."""

from collections.abc import Callable
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from chaos.engine import actions, economy
from chaos.engine.context import Context
from chaos.models import AgentDecision, Company, DecisionAction, Product, World


class Bench:
    """Drives single engine steps without the worker."""

    def __init__(self, session: Session, world_id: int):
        self.session = session
        world = session.get(World, world_id)
        assert world is not None
        self.world: World = world
        self.ctx = Context(session, world, 0)

    def at(self, day: int, hour: int) -> Context:
        self.ctx.flush()
        self.session.flush()
        self.ctx = Context(self.session, self.world, (day - 1) * 24 + hour)
        self.world.current_tick = self.ctx.tick
        return self.ctx

    def company(self, index: int = 0) -> Company:
        return list(self.ctx.companies.values())[index]

    def act(self, company: Company, *raw: dict, talks: bool = True) -> list[DecisionAction]:
        """Submit a decision the way an agent does, and carry it out."""
        ctx = self.ctx
        agent = ctx.agents[company.id]
        decision = AgentDecision(
            world_id=self.world.id, agent_id=agent.id, company_id=company.id, day=ctx.day, decision_type="test",
            reasoning_summary="", expected_outcome="", risk_assessment="low", provider="test", model="test",
        )
        self.session.add(decision)
        self.session.flush()
        rows = [DecisionAction(decision_id=decision.id, position=i, type=r["type"], parameters=r) for i, r in enumerate(raw)]
        self.session.add_all(rows)
        self.session.flush()
        actions.carry_out_decisions(ctx)
        if talks:
            self.hold_talks()
        decision.day = -decision.id  # lets a test act twice a day
        self.session.flush()
        return rows

    def hold_talks(self) -> None:
        """Skip to the end of today's meetings, then come back to this hour."""
        ctx, now = self.ctx, (self.ctx.tick, self.ctx.hour)
        ctx.tick, ctx.hour = (ctx.day - 1) * 24 + 18, 18
        actions.hold_meetings(ctx)
        ctx.tick, ctx.hour = now

    def found(self, index: int = 0, region: str = "solhaven", market: str = "food") -> Company:
        company = self.company(index)
        rows = self.act(company, {"type": "establish_company", "name": f"Testing Co {index}", "mission": "", "home_region": region, "focus_market": market})
        assert rows[0].status == "executed", rows[0].detail
        return company

    def product(self, company: Company, market: str = "food", price: str = "12", units: int = 20) -> Product:
        rows = self.act(company, {"type": "create_product", "name": f"{market} item", "description": "", "market": market,
                                  "tier": "standard", "target_price": price, "units_per_day": units})
        assert rows[0].status == "executed", rows[0].detail
        return self.ctx.products_of(company.id)[-1]

    def grant(self, company: Company, amount: str) -> None:
        """Move money from incumbents, so tests can fund a company without creating any."""
        self.ctx.pay(self.ctx.general, company.entity_id, Decimal(amount), "operations", "capital", "test_funding", "Test funding")


@pytest.fixture
def bench(session: Session, world_id: int) -> Bench:
    b = Bench(session, world_id)
    economy.update_conditions(b.ctx)
    economy.calculate_demand(b.ctx)
    economy.update_markets(b.ctx)
    b.at(1, 6)
    return b


@pytest.fixture
def books_balance(bench: Bench) -> Callable[[], None]:
    from chaos.ledger.service import reconcile

    def check() -> None:
        bench.ctx.flush()
        bench.session.flush()
        assert reconcile(bench.session, bench.world.id) == []

    return check


