"""Events and the news written about them."""

from collections import defaultdict
from collections.abc import Sequence
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ...models import Company, Event, Market, NewsArticle, NewsArticleEvent, Region
from ..deps import Before, Db, Id, Limit, LiveWorld, by_id
from ..schemas import EventOut, EventPage, NewsOut, NewsPage, Ref

router = APIRouter()
Category = Annotated[str | None, Query(max_length=120)]


def _events(session: Session, rows: Sequence[Event]) -> list[EventOut]:
    companies = by_id(session, Company, [i for e in rows for i in (e.company_id, e.other_company_id)])
    regions = by_id(session, Region, (e.region_id for e in rows))
    markets = by_id(session, Market, (e.market_id for e in rows))

    def ref(found: dict[int | None, Any], key: int | None) -> Ref | None:
        return Ref.model_validate(found[key]) if key in found else None

    return [
        EventOut(
            id=e.id, tick=e.tick, day=e.day, hour=max(e.tick, 0) % 24, kind=e.kind, category=e.category, title=e.title,
            description=e.description, major=e.major, company=ref(companies, e.company_id),
            other_company=ref(companies, e.other_company_id), region=ref(regions, e.region_id),
            market=ref(markets, e.market_id), end_day=e.end_day,
        )
        for e in rows
    ]


@router.get("/events", tags=["history"])
def get_events(
    session: Db, world: LiveWorld, limit: Limit = 50, before: Before = None, major: bool | None = None,
    category: Category = None, company_id: Id | None = None,
) -> EventPage:
    """Newest first. `major=true` gives the milestones shown on the timeline."""
    query = select(Event).where(Event.world_id == world.id).order_by(Event.id.desc()).limit(limit + 1)
    if before:
        query = query.where(Event.id < before)
    if major is not None:
        query = query.where(Event.major == major)
    if category:
        query = query.where(Event.category == category)
    if company_id:
        query = query.where(or_(Event.company_id == company_id, Event.other_company_id == company_id))
    rows = session.scalars(query).all()
    items = _events(session, rows[:limit])
    return EventPage(items=items, next_before=items[-1].id if len(rows) > limit else None)


@router.get("/news", tags=["history"])
def get_news(
    session: Db, world: LiveWorld, limit: Limit = 20, before: Before = None, category: Category = None
) -> NewsPage:
    query = select(NewsArticle).where(NewsArticle.world_id == world.id).order_by(NewsArticle.id.desc()).limit(limit + 1)
    if before:
        query = query.where(NewsArticle.id < before)
    if category:
        query = query.where(NewsArticle.category == category)
    rows = session.scalars(query).all()
    items = _articles(session, rows[:limit])
    return NewsPage(items=items, next_before=items[-1].id if len(rows) > limit else None)


@router.get("/news/{article_id}", tags=["history"])
def get_article(session: Db, world: LiveWorld, article_id: int) -> NewsOut:
    row = session.scalar(select(NewsArticle).where(NewsArticle.id == article_id, NewsArticle.world_id == world.id))
    if row is None:
        raise HTTPException(404, "No such article.")
    return _articles(session, [row])[0]


def _articles(session: Session, rows: Sequence[NewsArticle]) -> list[NewsOut]:
    """Every article carries the event records it is based on."""
    links = session.execute(
        select(NewsArticleEvent.article_id, Event).join(Event, Event.id == NewsArticleEvent.event_id)
        .where(NewsArticleEvent.article_id.in_([r.id for r in rows])).order_by(Event.id)
    ).all()
    events = {e.id: e for e in _events(session, [event for _, event in links])}
    sources: dict[int, list[EventOut]] = defaultdict(list)
    for article_id, event in links:
        sources[article_id].append(events[event.id])
    return [
        NewsOut(
            id=r.id, day=r.day, category=r.category, headline=r.headline, body=r.body, importance=r.importance,
            author=r.author, events=sources[r.id],
        )
        for r in rows
    ]
