"""The HTTP API against a real database: contents, permissions and controls."""

import json
from collections.abc import Iterator
from decimal import Decimal

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from chaos import config
from chaos.api import security
from chaos.api.app import create_app
from chaos.api.deps import sampling
from chaos.db import transaction
from chaos.models import (
    Agent,
    AgentDecision,
    AiCall,
    AuditLog,
    Brand,
    BrandDay,
    Company,
    CompanyFinance,
    DecisionAction,
    EconomySnapshot,
    Event,
    JournalEntry,
    Market,
    MarketPrice,
    NewsArticle,
    NewsArticleEvent,
    Product,
    SimulationTick,
    World,
)

TOKEN = "correct horse battery staple"
BEARER = {"Authorization": f"Bearer {TOKEN}"}
CONTROLS = [
    ("post", "/api/simulation/start", None),
    ("post", "/api/simulation/pause", None),
    ("post", "/api/simulation/resume", None),
    ("post", "/api/simulation/speed", {"speed": 5}),
    ("post", "/api/simulation/step", {"hours": 1}),
    ("post", "/api/world/reset", {"confirm": "RESET NOVARA"}),
    ("patch", "/api/world/settings", {"sales_tax_rate": "0.1"}),
    ("get", "/api/audit", None),
]


@pytest.fixture
def client(database: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("CHAOS_ADMIN_TOKEN", TOKEN)
    monkeypatch.setenv("CHAOS_ADMIN_RATE_LIMIT_PER_MINUTE", "1000")
    config.get_settings.cache_clear()
    security.limiter.clear()
    # No context manager: the live-update listener has its own test.
    yield TestClient(create_app())
    security.limiter.clear()


def the_world() -> World:
    with transaction() as session:
        world = session.scalar(select(World).where(World.status != "archived"))
        assert world
        return world


def add_day(session: Session, world_id: int, day: int, **values: object) -> None:
    session.add(
        EconomySnapshot(
            world_id=world_id, day=day, price_index=1.0, inflation=0.0, growth=0.0, unemployment=0.1, confidence=1.0,
            active_companies=12, transactions=day, state_hash="x", **values,
        )
    )


def test_every_read_endpoint_answers_for_a_new_world(client: TestClient, world_id: int) -> None:
    paths = [p for p, methods in client.get("/api/openapi.json").json()["paths"].items() if "get" in methods]
    ids = {
        "company_id": client.get("/api/companies").json()[0]["id"], "ceo_id": client.get("/api/ceos").json()[0]["id"],
        "article_id": None,
    }
    checked = 0
    for path in paths:
        if path == "/api/audit" or "{article_id}" in path:
            continue
        response = client.get(path.format(**ids))
        assert response.status_code == 200, (path, response.text)
        checked += 1
    assert checked >= 24


def test_a_new_world_reports_capital_and_no_invented_statistics(client: TestClient, world_id: int) -> None:
    overview = client.get("/api/economy/overview").json()
    assert Decimal(overview["company_capital"]) == 120_000
    assert overview["latest"] is None and Decimal(overview["cumulative_revenue"]) == 0
    companies = client.get("/api/companies").json()
    assert len(companies) == 12
    assert all(c["cash"] == "10000.00" and c["market_share"] is None and c["last_statement"] is None for c in companies)
    assert client.get("/api/economy/history").json()["days"] == []
    assert client.get("/api/news").json() == {"items": [], "next_before": None}
    assert client.get("/api/world/status").json()["worker_alive"] is False


def test_without_a_world(client: TestClient) -> None:
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/world").status_code == 404
    assert client.post("/api/simulation/start", headers=BEARER).status_code == 404
    body = {"confirm": "RESET NOVARA", "population": 60}
    assert client.post("/api/world/reset", json=body, headers=BEARER).status_code == 204
    assert client.get("/api/world").json()["population"] == 60


def test_statements_sampling_and_totals(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        company = session.scalars(select(Company).order_by(Company.id)).first()
        assert company
        company_id = company.id
        for day in range(1, 1001):
            session.add(CompanyFinance(world_id=world_id, company_id=company_id, day=day, revenue=Decimal("10.01"), net_profit=1, units_sold=2))
            add_day(session, world_id, day, gdp=2)
    short = client.get(f"/api/companies/{company_id}/financials?days=30").json()
    assert short["stride"] == 1 and [d["day"] for d in short["days"]] == list(range(971, 1001))
    long = client.get("/api/economy/history?days=5000").json()
    assert long["stride"] == 3 and len(long["days"]) <= 400 and long["days"][-1]["day"] == 1000
    detail = client.get(f"/api/companies/{company_id}").json()
    assert (detail["revenue_total"], detail["revenue_7d"], detail["profit_7d"]) == ("10010.00", "70.07", "7.00")
    assert detail["units_sold"] == 2000  # what this company sold, whoever owns the products now


def test_sampling_never_follows_the_weekly_tax_cycle() -> None:
    for last in range(1, 6000):
        first, stride = sampling(last, 5000)
        assert stride == 1 or stride % 7
        assert (last - first) // stride + 1 <= 400


def test_counters_of_the_day_are_empty_until_production_starts(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        company = session.scalars(select(Company).order_by(Company.id)).first()
        market = session.scalars(select(Market).where(Market.key == "food")).one()
        world = session.get(World, world_id)
        assert company and world
        session.add(Product(
            world_id=world_id, company_id=company.id, market_id=market.id, name="Loaf", tier="standard", price=5, quality=50,
            status="active", launched_day=1, sold_today=9, produced_today=8, unmet_demand=7,
        ))
        world.current_tick = 24 + 5  # day 2, 05:00: the counters are still those of day 1

    def counters() -> tuple[int, int, int]:
        loaf = client.get("/api/marketplace").json()[0]
        return loaf["sold_today"], loaf["produced_today"], loaf["unmet_demand"]

    assert counters() == (0, 0, 0)
    with transaction() as session:
        world = session.get(World, world_id)
        assert world
        world.current_tick = 24 + 6
    assert counters() == (9, 8, 7)


def test_events_page_without_gaps_or_repeats(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        session.add_all(
            Event(world_id=world_id, tick=i, day=i // 24 + 1, kind="k", category="market", title=f"E{i}", major=i % 2 == 0)
            for i in range(25)
        )
    seen, before = [], None
    while True:
        page = client.get("/api/events", params={"limit": 10, "category": "market", **({"before": before} if before else {})}).json()
        seen += [e["title"] for e in page["items"]]
        if (before := page["next_before"]) is None:
            break
    assert seen == [f"E{i}" for i in reversed(range(25))]
    assert all(e["major"] for e in client.get("/api/events?major=true").json()["items"])


def test_news_lists_its_sources(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        event = session.scalars(select(Event)).one()
        article = NewsArticle(world_id=world_id, day=1, category="economy", headline="H", body="B", importance=1, author="template")
        session.add(article)
        session.flush()
        session.add(NewsArticleEvent(article_id=article.id, event_id=event.id))
    item = client.get("/api/news").json()["items"][0]
    assert [e["title"] for e in item["events"]] == ["The Republic of Novara opens its free market"]
    assert client.get(f"/api/news/{item['id']}").json() == item


def test_established_brands_show_their_price_and_the_last_seven_closed_days(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        food, energy = (session.scalars(select(Market).where(Market.key == key)).one() for key in ("food", "energy"))
        first, second, third = session.scalars(select(Brand).where(Brand.market_id == food.id).order_by(Brand.id)).all()
        first.price_factor, food.reference_price = 1.5, Decimal("10.00")
        world = session.get(World, world_id)
        assert world
        world.price_level = 1.1
        for day in range(1, 9):
            add_day(session, world_id, day)
            session.add(MarketPrice(
                world_id=world_id, market_id=food.id, day=day, average_price=10, units_sold=0, company_revenue=0,
                incumbent_revenue=100, products_offered=0, demand_index=1.0, concentration=0.0,
            ))
        for brand, day, units, revenue in ((first, 1, 9, 90), (first, 2, 2, 30), (second, 8, 4, 44), (second, 9, 5, 55)):
            session.add(BrandDay(world_id=world_id, brand_id=brand.id, day=day, units_sold=units, revenue=revenue))
        session.execute(delete(Brand).where(Brand.market_id == energy.id))
        names = second.name, first.name, third.name
    markets = {m["key"]: m for m in client.get("/api/economy/markets").json()}
    brands = markets["food"]["brands"]
    # Days 2 to 8 are the last seven closed ones: day 1 is too old and day 9 is still going on.
    assert [(b["name"], b["units"], Decimal(b["revenue"])) for b in brands] == [(names[0], 4, 44), (names[1], 2, 30), (names[2], 0, 0)]
    assert brands[1]["price"] == "16.50"
    assert Decimal(markets["food"]["other_brands_revenue"]) == 700 - 74
    assert markets["energy"]["brands"] == []


def test_marketplace_shows_only_products_on_sale(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        company = session.scalars(select(Company)).first()
        market = session.scalars(select(Market).where(Market.key == "food")).one()
        assert company
        for name, status in (("Loaf", "active"), ("Old loaf", "discontinued")):
            session.add(Product(world_id=world_id, company_id=company.id, market_id=market.id, name=name, tier="standard", price=5, quality=50, status=status, launched_day=1))
    assert [p["name"] for p in client.get("/api/marketplace?market=food").json()] == ["Loaf"]
    assert client.get("/api/marketplace?market=energy").json() == []
    assert client.get("/api/marketplace").json()[0]["rating"] is None
    assert len(client.get(f"/api/companies/{company.id}/products").json()) == 2


def test_decisions_name_what_they_mention_and_survive_nonsense(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        company = session.scalars(select(Company).order_by(Company.id)).first()
        agent = session.scalars(select(Agent).where(Agent.ceo_id == company.ceo_id)).one() if company else None
        assert company and agent
        decision = AgentDecision(
            world_id=world_id, agent_id=agent.id, company_id=company.id, day=1, decision_type="deal", risk_assessment="low",
            provider="mock", model="m",
        )
        session.add(decision)
        session.flush()
        for position, value in enumerate([company.id, 10**30, -1, True, "x", None, {"a": 1}]):
            session.add(DecisionAction(decision_id=decision.id, position=position, type="propose", parameters={"company_id": value}))
    actions = client.get(f"/api/ceos/{company.ceo_id}/decisions").json()["items"][0]["actions"]
    assert [a["names"] for a in actions] == [{"company_id": company.name}] + [{}] * 6


def configure_ai(monkeypatch: pytest.MonkeyPatch, **values: str) -> None:
    for name, value in values.items():
        monkeypatch.setenv(f"CHAOS_{name.upper()}", value)
    config.get_settings.cache_clear()


def add_decision(session: Session, world_id: int, agent: Agent, day: int, source: str, error: str | None = None) -> None:
    company = session.scalars(select(Company).where(Company.ceo_id == agent.ceo_id)).one()
    real = source in ("ai", "cached")
    session.add(AgentDecision(
        world_id=world_id, agent_id=agent.id, company_id=company.id, day=day, decision_type="hold", risk_assessment="low",
        provider="anthropic" if real else "mock", model="claude-x" if real else "strategist-1", source=source,
        used_fallback=source == "fallback", error=error,
    ))


def add_call(session: Session, world_id: int, agent: Agent, day: int, *, ok: bool = True, provider: str = "anthropic", **values: object) -> None:
    session.add(AiCall(world_id=world_id, agent_id=agent.id, day=day, category="ceo", provider=provider, model="claude-x", ok=ok, **values))


def test_activity_keeps_real_ai_apart_from_everything_else(client: TestClient, world_id: int, monkeypatch: pytest.MonkeyPatch) -> None:
    configure_ai(monkeypatch, ai_provider="anthropic", anthropic_api_key="secret-key")
    with transaction() as session:
        real, mock, cached, fallback = session.scalars(select(Agent).where(Agent.ceo_id.is_not(None)).order_by(Agent.id).limit(4)).all()
        add_decision(session, world_id, real, 1, "ai")
        add_decision(session, world_id, mock, 1, "mock")
        add_decision(session, world_id, cached, 1, "cached")
        add_decision(session, world_id, fallback, 1, "fallback", "timed out: secret detail")
        # The first answer was no use, the second was.
        add_call(session, world_id, real, 1, ok=False, error="bad", input_tokens=100, output_tokens=10, cost_usd=Decimal("0.01"), latency_ms=1000)
        add_call(session, world_id, real, 1, input_tokens=200, output_tokens=20, cache_read_tokens=50, cost_usd=Decimal("0.02"), latency_ms=2000)
        add_call(session, world_id, mock, 1, provider="mock", latency_ms=1)
        add_call(session, world_id, fallback, 1, ok=False, error="timed out: secret detail", usage_estimated=True,
                 input_tokens=5000, output_tokens=16000, cost_usd=Decimal("0.5"), latency_ms=9000)
    response = client.get("/api/agents/activity")
    assert "secret" not in response.text
    activity = response.json()
    assert activity["decisions_by_source"] == {"ai": 1, "mock": 1, "cached": 1, "fallback": 1}
    total = activity["total"]
    assert (total["requests"], total["failed"], total["assumed_requests"]) == (3, 2, 1)
    assert (total["input_tokens"], total["output_tokens"], total["cache_read_tokens"], Decimal(total["cost_usd"])) == (300, 30, 50, Decimal("0.03"))
    assert (total["assumed_tokens"], Decimal(total["assumed_cost_usd"])) == (21000, Decimal("0.5"))
    assert activity["tokens_today"] == 21330
    assert [u["provider"] for u in activity["usage"]] == ["anthropic"]
    assert activity["ai"]["mode"] == "active"
    decisions = {d["source"]: d for d in activity["recent_decisions"]}
    assert decisions["mock"]["usage"] is None and decisions["cached"]["usage"] is None
    usage = decisions["ai"]["usage"]
    assert (usage["requests"], usage["failed"], usage["input_tokens"], usage["latency_ms"], usage["model"]) == (2, 1, 300, 3000, "claude-x")
    assert decisions["fallback"]["error"] == "timed out" and decisions["fallback"]["usage"]["input_tokens"] == 0
    assert {a["last_decision_source"]: a["last_latency_ms"] for a in activity["agents"]} == {"ai": 3000, "mock": 0, "cached": None, "fallback": 9000, None: None}


def test_activity_says_which_mode_is_active(client: TestClient, world_id: int, monkeypatch: pytest.MonkeyPatch) -> None:
    def mode() -> tuple[str, str | None]:
        ai = client.get("/api/agents/activity").json()["ai"]
        return ai["mode"], ai["last_error"]

    assert mode() == ("mock", None)
    configure_ai(monkeypatch, ai_provider="anthropic", anthropic_api_key="")
    assert mode() == ("no_key", None)
    configure_ai(monkeypatch, anthropic_api_key="secret-key")
    assert mode() == ("waiting", None)
    with transaction() as session:
        first, second = session.scalars(select(Agent).where(Agent.ceo_id.is_not(None)).order_by(Agent.id).limit(2)).all()
        add_call(session, world_id, first, 1, ok=False, error="rate limited: detail")
    assert mode() == ("failing", "rate limited")
    with transaction() as session:
        add_call(session, world_id, second, 1, input_tokens=10, cost_usd=Decimal("1"))
    assert mode() == ("active", None)
    configure_ai(monkeypatch, ai_total_cost_budget_usd="1")
    assert mode() == ("budget_reached", None)
    configure_ai(monkeypatch, ai_total_cost_budget_usd="25")
    with transaction() as session:
        add_decision(session, world_id, first, 1, "fallback", "AI budget reached")
    assert mode() == ("budget_reached", None)


@pytest.mark.parametrize("path", ["/api/companies/999999", "/api/ceos/999999", "/api/ceos/999999/memory", "/api/news/999999"])
def test_unknown_records_are_404(client: TestClient, world_id: int, path: str) -> None:
    assert client.get(path).status_code == 404


@pytest.mark.parametrize("path", [
    "/api/events?limit=201", "/api/economy/history?days=0", "/api/companies/abc", f"/api/companies/{10**30}", "/api/ceos/0",
    "/api/events?category=a%00b", "/api/marketplace?market=%00", "/api/transactions?kind=%00",
])
def test_out_of_range_input_is_rejected(client: TestClient, world_id: int, path: str) -> None:
    assert client.get(path).status_code == 422


# --- permissions --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("method,path,body", CONTROLS)
def test_controls_need_the_administrator(client: TestClient, world_id: int, method: str, path: str, body: dict | None) -> None:
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Cookie": "chaos_admin=9999999999.00"}):
        assert client.request(method, path, json=body, headers=headers).status_code == 401
    assert the_world().status == "paused" and the_world().id == world_id


@pytest.mark.parametrize("method,path,body", CONTROLS)
@pytest.mark.parametrize("token", ["", "   ", "short"])
def test_controls_are_off_without_a_configured_token(
    client: TestClient, world_id: int, monkeypatch: pytest.MonkeyPatch, method: str, path: str, body: dict | None, token: str
) -> None:
    monkeypatch.setenv("CHAOS_ADMIN_TOKEN", token)
    config.get_settings.cache_clear()
    for headers in ({}, {"Authorization": "Bearer "}, {"Authorization": "Bearer short"}, BEARER):
        assert client.request(method, path, json=body, headers=headers).status_code == 403


def test_sign_in_sets_a_protected_cookie_that_expires(client: TestClient, world_id: int, monkeypatch: pytest.MonkeyPatch) -> None:
    assert client.post("/api/auth/login", json={"token": "nope"}).status_code == 401
    response = client.post("/api/auth/login", json={"token": TOKEN})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and TOKEN not in cookie
    assert client.get("/api/auth/session").json() == {"admin": True, "admin_enabled": True}
    assert client.post("/api/simulation/speed", json={"speed": 2}).status_code == 204

    assert client.post("/api/simulation/speed", json={"speed": 3}, headers={"Origin": "https://evil.example"}).status_code == 401
    assert the_world().speed == 2

    now = security.time.time()
    monkeypatch.setattr(security.time, "time", lambda: now + security.SESSION_SECONDS + 1)
    assert client.get("/api/auth/session").json()["admin"] is False


def test_changing_the_token_ends_sessions(client: TestClient, world_id: int, monkeypatch: pytest.MonkeyPatch) -> None:
    client.post("/api/auth/login", json={"token": TOKEN})
    monkeypatch.setenv("CHAOS_ADMIN_TOKEN", "another long token")
    config.get_settings.cache_clear()
    assert client.get("/api/auth/session").json()["admin"] is False


def test_sign_in_attempts_are_limited(client: TestClient, world_id: int) -> None:
    codes = [client.post("/api/auth/login", json={"token": "guess"}).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[-1] == 429


def test_guesses_by_bearer_token_use_up_the_same_limit(client: TestClient, world_id: int) -> None:
    def ask(token: str) -> int:
        return client.get("/api/auth/session", headers={"Authorization": f"Bearer {token}"}).status_code

    assert [ask("guess") for _ in range(10)] == [200] * 10
    assert ask("guess") == 429 and ask(TOKEN) == 429  # a right guess is not confirmed either
    assert client.get("/api/auth/session").status_code == 200


def test_signing_out_ends_a_copied_session(client: TestClient, world_id: int) -> None:
    client.post("/api/auth/login", json={"token": TOKEN})
    copied = {"Cookie": f"chaos_admin={client.cookies['chaos_admin']}"}
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.clear()
    assert client.get("/api/auth/session", headers=copied).json()["admin"] is False


def test_a_token_may_hold_any_characters(client: TestClient, world_id: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHAOS_ADMIN_TOKEN", "sléutel-van-Novara")
    config.get_settings.cache_clear()
    assert client.post("/api/auth/login", json={"token": "sléutel-van-Novara"}).status_code == 200
    client.cookies.clear()
    header = [(b"authorization", "Bearer sléutel-van-Novara".encode())]
    assert client.get("/api/auth/session", headers=header).json()["admin"] is True


def test_reads_are_limited_per_client(client: TestClient, world_id: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHAOS_RATE_LIMIT_PER_MINUTE", "5")
    config.get_settings.cache_clear()
    # A forwarded address is ignored unless the API is told it sits behind a proxy.
    codes = [client.get("/api/health", headers={"X-Forwarded-For": f"10.0.0.{i}"}).status_code for i in range(7)]
    assert codes.count(200) == 5 and codes[-1] == 429
    monkeypatch.setenv("CHAOS_TRUST_PROXY_HEADERS", "true")
    config.get_settings.cache_clear()
    assert client.get("/api/health", headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 200


def test_secrets_never_leave_the_server(client: TestClient, world_id: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHAOS_ANTHROPIC_API_KEY", "sk-secret-value")
    config.get_settings.cache_clear()
    response = client.get("/api/world/settings", headers=BEARER)
    assert response.json()["ai"]["api_key_configured"] is True
    assert "sk-secret-value" not in response.text and TOKEN not in response.text


@pytest.mark.parametrize("body", ['{"speed": NaN}', '{"speed": 1e999}', '{"speed": Infinity}', "{", '"x"'])
def test_malformed_bodies_are_422(client: TestClient, world_id: int, body: str) -> None:
    headers = {**BEARER, "Content-Type": "application/json"}
    assert client.post("/api/simulation/speed", content=body, headers=headers).status_code == 422


def test_odd_sign_in_requests_are_refused_politely(client: TestClient, world_id: int) -> None:
    json_header = {"Content-Type": "application/json"}
    surrogate = client.post("/api/auth/login", content='{"token": "\\ud800"}', headers=json_header)
    assert surrogate.status_code in (401, 422)
    assert client.post("/api/auth/login", json={"token": TOKEN}, headers={"Origin": "http://["}).status_code == 403
    mistyped = client.post("/api/auth/login", json={"token": TOKEN, "tokn": "secret-typo"})
    assert mistyped.status_code == 422 and "secret-typo" not in mistyped.text and TOKEN not in mistyped.text
    assert client.post("/api/auth/login", content=b"x" * 70_000, headers=json_header).status_code == 413


def test_internal_errors_are_not_published(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        session.add(SimulationTick(
            world_id=world_id, tick=0, day=1, hour=0, steps="1", status="failed", worker="w",
            error="IntegrityError: (psycopg) insert into bank_accounts [parameters: secret]",
        ))
    response = client.get("/api/world")
    assert response.json()["recent_ticks"][0]["error"] == "IntegrityError" and "secret" not in response.text


# --- controls -----------------------------------------------------------------------------------------------


def test_run_pause_and_step(client: TestClient, world_id: int) -> None:
    def post(path: str, body: dict | None = None) -> int:
        return client.post(f"/api/simulation/{path}", json=body, headers=BEARER).status_code

    assert post("start") == 204
    world = the_world()
    assert world.status == "running" and world.next_tick_at
    assert post("start") == 204 and the_world().next_tick_at == world.next_tick_at
    assert post("step", {"hours": 1}) == 409
    assert post("pause") == 204
    assert post("step", {"hours": 24}) == 204 and post("step", {"hours": 1}) == 204
    assert the_world().step_requests == 25
    assert post("pause") == 204 and the_world().step_requests == 0
    assert post("step", {"hours": 25}) == 204
    assert post("step", {"hours": 0}) == 422 and post("step", {"hours": 241}) == 422
    assert [post("step", {"hours": 240}) for _ in range(3)] == [204, 204, 409]


def test_resume_clears_a_halt(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        world = session.get_one(World, world_id)
        world.status, world.last_error = "halted", "boom"
    client.post("/api/simulation/resume", headers=BEARER)
    assert (the_world().status, the_world().last_error) == ("running", None)


@pytest.mark.parametrize("speed", [0, -1, 6001, "NaN", "Infinity", None])
def test_speed_is_bounded(client: TestClient, world_id: int, speed: object) -> None:
    assert client.post("/api/simulation/speed", json={"speed": speed}, headers=BEARER).status_code == 422


def test_settings_change_policy_only_and_are_audited(client: TestClient, world_id: int) -> None:
    def patch(body: dict) -> int:
        return client.patch("/api/world/settings", json=body, headers=BEARER).status_code

    assert patch({"sales_tax_rate": "0.12"}) == 204
    assert client.get("/api/world/settings").json()["world"]["sales_tax_rate"] == "0.1200"
    for body in ({}, {"money_supply": "1"}, {"corporate_tax_rate": "2"}, {"base_interest_rate": "-1"}):
        assert patch(body) == 422
    log = client.get("/api/audit", headers=BEARER).json()
    assert [(e["action"], e["detail"]) for e in log] == [("world.settings", {"sales_tax_rate": "0.12"})]


def test_reset_needs_confirmation_and_keeps_history(client: TestClient, world_id: int) -> None:
    def reset(**body: object) -> int:
        return client.post("/api/world/reset", json=body, headers=BEARER).status_code

    assert reset(confirm="yes") == 422 and reset() == 422 and the_world().id == world_id
    with transaction() as session:
        before = session.scalar(select(func.count()).select_from(JournalEntry).where(JournalEntry.world_id == world_id))
    assert reset(confirm="RESET NOVARA", seed=5) == 204
    world = the_world()
    assert world.id != world_id and world.seed == 5 and world.status == "paused"
    with transaction() as session:
        assert session.get_one(World, world_id).status == "archived"
        after = session.scalar(select(func.count()).select_from(JournalEntry).where(JournalEntry.world_id == world_id))
        assert before == after
        assert session.scalars(select(AuditLog)).one().action == "world.reset"
    assert client.get("/api/world").json()["population"] == 60
    assert len(client.get("/api/companies").json()) == 12


def test_controls_give_up_when_the_world_is_locked(client: TestClient, world_id: int) -> None:
    with transaction() as session:
        session.get_one(World, world_id, with_for_update=True)
        response = client.post("/api/simulation/start", headers=BEARER)
    assert response.status_code == 503 and response.headers["retry-after"]


def test_control_calls_announce_themselves(client: TestClient, world_id: int, database: str) -> None:
    with psycopg.connect(database.replace("+psycopg", ""), autocommit=True) as listener:
        listener.execute("listen chaos_updates")
        client.post("/api/simulation/start", headers=BEARER)
        message = next(listener.notifies(timeout=5))
    assert json.loads(message.payload) == {"type": "world", "world_id": world_id}


def test_database_failure_is_a_503(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from chaos import db

    monkeypatch.setenv("CHAOS_DATABASE_URL", "postgresql+psycopg://x:y@127.0.0.1:1/none")
    config.get_settings.cache_clear()
    db.get_engine.cache_clear()
    db.session_factory.cache_clear()
    response = client.get("/api/health")
    assert response.status_code == 503 and "127.0.0.1" not in response.text
