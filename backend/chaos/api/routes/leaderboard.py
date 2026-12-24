from decimal import Decimal

from fastapi import APIRouter

from ...money import ZERO
from ..deps import Db, LiveWorld, company_summaries, last_closed_day
from ..schemas import CeoRef, CompanyRef, CompanySummary, LeaderboardOut, LeaderboardRow

router = APIRouter()
STATUS_ORDER = {"active": 0, "distressed": 0, "acquired": 1, "bankrupt": 1}


def stability_score(company: CompanySummary) -> float:
    """0..100: half for cash covering 14 days of the last day's costs, half for owning more than it owes.

    Without a statement there is nothing owed and nothing spent, so a company with capital scores 100.
    """
    if company.status in ("bankrupt", "acquired"):
        return 0.0
    s = company.last_statement
    if s is None:
        return 100.0
    costs = s.cost_of_goods + s.wages + s.rent + s.marketing + s.research + s.other_expenses + s.interest + s.taxes
    runway = min(Decimal(1), s.cash / (costs * 14)) if costs > 0 else Decimal(1)
    solvency = min(Decimal(1), max(ZERO, s.equity / s.total_assets)) if s.total_assets > 0 else ZERO
    return round(float(runway + solvency) * 50, 1)


@router.get("/leaderboard", tags=["leaderboard"])
def get_leaderboard(session: Db, world: LiveWorld) -> LeaderboardOut:
    """Ordered by valuation, with closed companies last. Clients may re-rank on any column."""
    rows = [
        LeaderboardRow(
            company=CompanyRef(id=c.id, name=c.name, status=c.status), ceo=CeoRef.model_validate(c.ceo),
            established=c.established,
            net_worth=c.last_statement.equity if c.last_statement else c.cash,
            valuation=c.valuation, revenue_7d=c.revenue_7d, profit_7d=c.profit_7d,
            margin_7d=float(c.profit_7d / c.revenue_7d) if c.revenue_7d > 0 else None,
            market_share=c.market_share, satisfaction=c.satisfaction, innovation=c.innovation,
            stability=stability_score(c),
        )
        for c in company_summaries(session, world)
    ]
    rows.sort(key=lambda r: (STATUS_ORDER[r.company.status], -r.valuation, r.company.id))
    return LeaderboardOut(day=world.day, last_closed_day=last_closed_day(session, world.id), rows=rows)
