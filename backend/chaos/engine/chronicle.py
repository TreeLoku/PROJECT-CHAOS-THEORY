"""Steps 17 and 18: news and milestones. Articles are assembled from event records and figures already in the database."""

from decimal import Decimal

from sqlalchemy import select

from ..models import CompanyFinance, Event, NewsArticle, NewsArticleEvent
from .context import Context

IMPORTANCE = {
    "bankruptcy": 5, "acquisition": 5, "recession": 5, "milestone": 4, "investment": 4, "market_created": 4, "disaster": 4,
    "boom": 4, "distress": 4, "company_founded": 3, "market_close": 1,
}
CATEGORY = {"world": "economy", "company": "company", "market": "market", "finance": "company", "labour": "economy", "deal": "deals"}
MAX_ARTICLES = 8
VALUATION_STEPS = [25_000, 50_000, 100_000, 250_000, 500_000, 1_000_000, 2_500_000]


def publish_news(ctx: Context, finances: dict[int, CompanyFinance]) -> None:
    """One article per notable event since the previous edition, plus a daily market report."""
    fresh = ctx.session.scalars(
        select(Event)
        .where(
            Event.world_id == ctx.world.id, Event.tick >= ctx.tick - 24, Event.tick <= ctx.tick,
            # Milestones are recorded after the paper is printed; everything else from that hour has been reported already.
            ~select(NewsArticleEvent.event_id).where(NewsArticleEvent.event_id == Event.id).exists(),
        )
        .order_by(Event.id)
    ).all()
    notable = [e for e in fresh if e.major or e.kind in ("breakthrough", "supply_contract", "expansion")]
    notable.sort(key=lambda e: (-IMPORTANCE.get(e.kind, 3 if e.major else 2), e.id))
    for event in notable[:MAX_ARTICLES]:
        _article(ctx, event, event.title, _body(ctx, event, finances))
    _market_report(ctx, finances)


def _article(ctx: Context, event: Event, headline: str, body: str) -> None:
    category = "bankruptcy" if event.kind == "bankruptcy" else "acquisition" if event.kind == "acquisition" else CATEGORY[event.category]
    article = NewsArticle(
        world_id=ctx.world.id, day=ctx.day, category=category, headline=headline, body=body,
        importance=IMPORTANCE.get(event.kind, 3 if event.major else 2), author="template",
    )
    ctx.session.add(article)
    ctx.session.flush()
    ctx.session.add(NewsArticleEvent(article_id=article.id, event_id=event.id))


def _body(ctx: Context, event: Event, finances: dict[int, CompanyFinance]) -> str:
    parts = [event.description] if event.description else []
    for company_id in (event.company_id, event.other_company_id):
        row = finances.get(company_id) if company_id else None
        if row is None:
            continue
        company = ctx.companies[row.company_id]
        if company.status in ("active", "distressed") and row.revenue > 0:
            direction = "a profit" if row.net_profit >= 0 else "a loss"
            parts.append(
                f"{company.name} closed day {ctx.day} with {row.revenue:,.0f} NCR in sales and {direction} of "
                f"{abs(row.net_profit):,.0f} NCR. It is valued at {row.valuation:,.0f} NCR."
            )
    return " ".join(parts) or event.title


def _market_report(ctx: Context, finances: dict[int, CompanyFinance]) -> None:
    trading = sorted((f for f in finances.values() if f.revenue > 0), key=lambda f: (-f.revenue, f.company_id))
    if not trading:
        return
    total = sum((f.revenue for f in trading), Decimal(0))
    top, best = trading[0], max(trading, key=lambda f: (f.net_profit, -f.company_id))
    event = ctx.event(
        "market_close", "market", f"Day {ctx.day}: companies sell {total:,.0f} NCR", "", revenue=str(total),
        leader=ctx.companies[top.company_id].name, sellers=len(trading),
    )
    text = (
        f"{len(trading)} companies made sales today. {ctx.companies[top.company_id].name} led with {top.revenue:,.0f} NCR. "
        f"The best result was {best.net_profit:,.0f} NCR at {ctx.companies[best.company_id].name}."
    )
    _article(ctx, event, event.title, text)


def record_milestones(ctx: Context, finances: dict[int, CompanyFinance]) -> None:
    """Step 18. Milestones are remembered by key, so each is recorded once. They make tomorrow's paper."""
    reached = {
        e.data.get("key") for e in ctx.session.scalars(
            select(Event).where(Event.world_id == ctx.world.id, Event.kind == "milestone")
        )
    }

    def mark(key: str, title: str, description: str, company=None) -> None:
        if key not in reached:
            reached.add(key)
            ctx.event("milestone", "company" if company else "market", title, description, major=True, company=company, key=key)

    for company in ctx.live_companies:
        row = finances.get(company.id)
        if row is None:
            continue
        ceo = ctx.ceos[company.ceo_id].name
        if row.net_profit > 0 and row.revenue > 0:
            mark(f"profit:{company.id}", f"{company.name} posts its first daily profit", f"{ceo}'s company earned {row.net_profit:,.0f} NCR on day {ctx.day}.", company)
        for step in VALUATION_STEPS:
            if company.valuation >= step:
                mark(f"value:{step}:{company.id}", f"{company.name} is now worth more than {step:,} NCR",
                     f"{ceo} started with 10,000 NCR.", company)
    ranking = sorted((c for c in ctx.live_companies if c.established), key=lambda c: (-c.valuation, c.id))
    if ranking and ctx.day >= 5:
        last = ctx.session.scalar(
            select(Event).where(Event.world_id == ctx.world.id, Event.kind == "new_leader").order_by(Event.id.desc()).limit(1)
        )
        leader = ranking[0]
        ahead = len(ranking) < 2 or leader.valuation > ranking[1].valuation * Decimal("1.05")
        if ahead and (last is None or last.company_id != leader.id):
            ctx.event("new_leader", "company", f"{leader.name} becomes Novara's most valuable company",
                      f"It is valued at {leader.valuation:,.0f} NCR.", major=True, company=leader)
