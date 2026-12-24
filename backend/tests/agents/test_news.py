from contextlib import contextmanager
from decimal import Decimal

import pytest
from sqlalchemy import select

from chaos.agents import news
from chaos.agents.budget import Reservation, within_budget, worst_case
from chaos.agents.providers.base import Reply
from chaos.config import Settings
from chaos.models import AiCall, Event, NewsArticle, NewsArticleEvent, World

SOURCE = (
    "Emberline cuts prices by 12%. Emberline, run by Oliver, lowers its lamp from €1,150.00 to €1,012 in Port Solara."
)


@pytest.mark.parametrize(
    "text",
    [
        "Port Solara shoppers see Emberline's lamp at €1,012, down 12%.",
        "After the cut, Oliver asks €1012 instead of €1150.",
        "Prices fall in Port Solara.",
    ],
)
def test_supported_rewrites_pass(text):
    assert news.invention(text, SOURCE) is None


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Emberline cuts prices by 15%.", "number"),
        ("Emberline sells 12 lamps.", "number"),  # 12% is not 12
        ("Emberline cuts Marcus.", "name"),
        ("Marcus is angry with Emberline.", "word"),
        ("Oliver doubled sales.", "word"),
        ("Emberline nears bankruptcy.", "word"),
        ("Emberline cuts prices because of poor quality.", "word"),
        ("Emberline did not cut prices.", "word"),
        ("Emberline sells ten lamps.", "word"),
    ],
)
def test_inventions_are_caught(text, kind):
    assert news.invention(text, SOURCE).startswith(kind)


def test_facts_cannot_move_between_statements():
    source = news.Source(1, "Acme cuts prices", "Acme cuts Daily Loaf to €10.00. Borealis launches Harbor Loaf at €12.00.", (
        {"title": "Acme cuts prices", "description": "Acme cuts Daily Loaf to €10.00."},
        {"title": "Borealis launches Harbor Loaf", "description": "Borealis launches Harbor Loaf at €12.00."},
    ))
    assert news.invention("Acme lowers Daily Loaf to €10, and Borealis introduces Harbor Loaf.", source.statements)
    assert news.invention("Acme lowers Daily Loaf to €10. Borealis introduces Harbor Loaf at €12.", source.statements) is None
    for false in ("Borealis cuts Harbor Loaf to €10.00.", "Acme raises Daily Loaf to €10.00.", "Borealis is running out of cash."):
        assert news.invention(false, source.statements)


def test_the_sign_and_the_unit_of_an_amount_are_facts():
    source = "The best result was -€824 at Fairprice Hall, with €1,346.50 in sales from 12 orders."
    for true in ("Fairprice Hall was best with −€824.", "Sales at Fairprice Hall: €1346.50 from 12 orders."):
        assert news.invention(true, source) is None
    for false in ("Fairprice Hall was best with €824.", "Fairprice Hall sales: -€1,346.50.", "Fairprice Hall sales: €12.", "Fairprice Hall sales: €1,346."):
        assert news.invention(false, source).startswith("number")


def test_accept_ignores_malformed_items_and_bounds_length():
    source = {1: news.Source(1, "Emberline cuts prices", SOURCE, ())}
    good = {"id": 1, "headline": "Prices fall at Emberline", "body": "Oliver lowers the lamp to €1,012."}
    assert news.accept(source, {"articles": [good]}) == {1: (good["headline"], good["body"])}
    for bad in (None, {}, {"articles": 3}, {"articles": [3, {"id": True}, {"id": 1}, {**good, "id": 9},
                {**good, "headline": None}, {**good, "body": "lamp " * 300}]}):
        assert news.accept(source, bad) == {}


@pytest.fixture(autouse=True)
def one_session(request, monkeypatch):
    """`news` works in the test's own session, so what it wrote is visible right away."""
    if "session" not in request.fixturenames:
        return
    session = request.getfixturevalue("session")

    @contextmanager
    def shared():
        yield session
        session.commit()

    monkeypatch.setattr(news, "transaction", shared)


@pytest.fixture
def world(session):
    world = World(name="Test", seed=1, status="archived")
    session.add(world)
    session.flush()
    event = Event(world_id=world.id, tick=30, day=2, kind="price", category="company", title="Emberline cuts prices by 12%", description=SOURCE)
    articles = [
        NewsArticle(world_id=world.id, day=2, category="company", headline=f"Emberline cuts prices {i}", body=SOURCE, importance=i, author="Novara Newswire")
        for i in (1, 2)
    ]
    session.add_all([event, *articles])
    session.flush()
    session.add_all(NewsArticleEvent(article_id=a.id, event_id=event.id) for a in articles)
    session.commit()
    return world


class FakeClaude:
    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def complete(self, *args, **kwargs):
        self.calls += 1
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def settings(**kwargs):
    return Settings(_env_file=None, **{"ai_news": True, "ai_provider": "anthropic", **kwargs})


def reply(data, error=None):
    return Reply("anthropic", "claude-haiku-5-5", data, error, input_tokens=900, output_tokens=90, cost_usd=Decimal("0.01"))


def test_polish_keeps_only_the_faithful_rewrite(session, world):
    first, second = session.scalars(select(NewsArticle).where(NewsArticle.world_id == world.id).order_by(NewsArticle.id))
    claude = FakeClaude(reply({"articles": [
        {"id": first.id, "headline": "Emberline makes its lamp cheaper", "body": "Oliver now asks €1,012 in Port Solara."},
        {"id": second.id, "headline": "Emberline makes 99 lamps", "body": "Oliver now asks €1,012 in Port Solara."},
    ]}))
    assert news.polish(world.id, 2, settings=settings(), claude=claude) == 1
    session.expire_all()
    assert (first.author, second.author) == ("anthropic", "Novara Newswire")
    assert first.headline == "Emberline makes its lamp cheaper" and second.body == SOURCE
    call = session.scalars(select(AiCall).where(AiCall.world_id == world.id)).one()
    assert (call.category, call.ok, call.input_tokens, call.cost_usd) == ("news", True, 900, Decimal("0.010000"))


def test_articles_about_real_companies_are_left_alone(session, world, monkeypatch):
    monkeypatch.setattr(news, "real_names", lambda *_: frozenset({"Realwood"}))
    first, second = session.scalars(select(NewsArticle).where(NewsArticle.world_id == world.id).order_by(NewsArticle.id))
    first.body = original = "Emberline signs a contract with Realwood Ltd."
    session.commit()
    seen = []

    class Watching(FakeClaude):
        def complete(self, system, prompt, *args, **kwargs):
            seen.append(prompt)
            return super().complete(system, prompt, *args, **kwargs)

    answer = [{"id": a.id, "headline": "Emberline makes its lamp cheaper", "body": "Oliver now asks €1,012 in Port Solara."} for a in (first, second)]
    assert news.polish(world.id, 2, settings=settings(), claude=Watching(reply({"articles": answer}))) == 1
    session.expire_all()
    assert first.body == original and second.author == "anthropic"
    assert "Realwood" not in seen[0]


def test_polish_is_off_by_default_and_over_budget(session, world):
    claude = FakeClaude(reply(None))
    for off in (settings(ai_news=False), settings(ai_provider="mock"), settings(ai_daily_token_budget=100), settings(ai_total_cost_budget_usd=0)):
        assert news.polish(world.id, 2, settings=off, claude=claude) == 0
    assert claude.calls == 0


def test_polish_survives_failures(session, world):
    assert news.polish(world.id, 2, settings=settings(), claude=FakeClaude(RuntimeError("boom"))) == 0
    assert news.polish(world.id, 2, settings=settings(), claude=FakeClaude(reply(None, "timed out"))) == 0
    crashed, failed = session.scalars(select(AiCall).where(AiCall.world_id == world.id).order_by(AiCall.id))
    assert crashed.usage_estimated and crashed.cost_usd > 0  # it may have been billed
    assert failed.error == "timed out" and not failed.usage_estimated


def test_budget_counts_day_tokens_lifetime_cost_and_reservations(session, world):
    limits = settings(ai_daily_token_budget=1000, ai_total_cost_budget_usd=1.0)
    session.add_all(
        AiCall(world_id=world.id, day=day, category="ceo", provider="anthropic", model="m", ok=True, input_tokens=300,
               output_tokens=200, cost_usd=Decimal("0.3")) for day in (1, 2)
    )
    session.flush()
    assert within_budget(session, world.id, 2, limits)
    assert within_budget(session, world.id, 2, limits, Reservation(500, Decimal("0.4")))
    assert not within_budget(session, world.id, 2, limits, Reservation(501))
    assert not within_budget(session, world.id, 3, limits, Reservation(0, Decimal("0.41")))
    assert worst_case("claude-opus-5-6", 2000, 1000) == Reservation(2000, Decimal("0.025000"))
