"""The engine's articles and the optional rewriting by Claude fit together."""

import json
from decimal import Decimal

from sqlalchemy import select

from chaos.agents import news
from chaos.agents.providers.base import Reply
from chaos.config import Settings
from chaos.db import transaction
from chaos.engine import chronicle
from chaos.engine.context import Context
from chaos.models import NewsArticle, World


class Editor:
    """Stands in for Claude: rewrites every article, one of them with an invented figure."""

    def complete(self, system, user, schema, **_):
        articles = json.loads(user.split("\n")[1])
        for a in articles:
            title = a.pop("events")[0]["title"]
            a["body"] = f"{title}, says the port authority in a short statement."
        articles[-1]["body"] += " Sales rose 47%."
        return Reply("anthropic", "test", {"articles": articles}, cost_usd=Decimal("0.01"))


def test_claude_can_rewrite_the_engines_articles_but_not_invent_figures(world_id, database):
    with transaction() as s:
        ctx = Context(s, s.get_one(World, world_id), 23)
        for title in ("Harbour reopens after storm", "Foundry closes its gates"):
            ctx.event("test", "world", title, f"{title}, the port authority says in a short statement.", major=True)
        chronicle.publish_news(ctx, {})
    settings = Settings(ai_news=True, ai_provider="anthropic")
    changed = news.polish(world_id, 1, settings=settings, claude=Editor())
    with transaction() as s:
        bodies = s.scalars(select(NewsArticle.body).order_by(NewsArticle.id)).all()
    assert changed >= 1, "no article was offered for rewriting"
    assert not any("47%" in body for body in bodies)
