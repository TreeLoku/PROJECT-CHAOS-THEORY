"""Whole ticks with Claude as the CEOs, played by a local HTTP server. Everything on this side of the network is real: the
SDK with its retries and timeouts, the provider, the validation, the budget, the engine and the ledger."""

import json
import logging
import random
import re
import socket
import threading
import time
from collections import Counter, defaultdict
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from invariants import impossible
from sqlalchemy import func, select

from chaos import config, db
from chaos.db import transaction
from chaos.ledger.service import reconcile
from chaos.models import (
    AgentDecision,
    AgentMemory,
    AiCall,
    Ceo,
    Company,
    DecisionAction,
    Loan,
    Product,
    Transaction,
    World,
)
from chaos.worker import runner

KEY = "sk-ant-api03-integration-secret"


class Ask:
    """One request, as the server understood it."""

    def __init__(self, body: dict):
        self.body, self.text = body, json.dumps(body, ensure_ascii=False)
        self.ceo = re.match(r"You are (\w+),", body["system"][1]["text"])[1]
        self.data = json.loads(re.search(r"<novara_data>\n(.*?)\n</novara_data>", body["messages"][0]["content"], re.DOTALL)[1])
        self.report = self.data["report"]
        self.day = int(re.search(r"It is day (\d+)", body["messages"][0]["content"])[1])
        self.again = "previous_answer_refused" in self.data


def said(answer, stop="end_turn", **usage):
    text = answer if isinstance(answer, str) else json.dumps(answer)
    return 200, {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "stop_reason": stop, "stop_sequence": None,
        "content": [{"type": "text", "text": text}], "usage": {"input_tokens": 1000, "output_tokens": 100, **usage},
    }


def error(status, kind):
    return status, {"type": "error", "error": {"type": kind, "message": f"{kind} for {KEY}"}}


def decision(*actions, why="A plain reason."):
    return {"decision_type": "growth", "reasoning_summary": why, "expected_outcome": "More sales.", "risk_assessment": "low", "actions": list(actions)}


def sensible(ask: Ask, why="A plain reason."):
    """Found a company with a product on the first day, then advertise a little."""
    if not ask.report["company"]["established"]:
        homes = [r["key"] for r in ask.report["public"]["regions"]]
        return decision(
            {"type": "establish_company", "name": f"{ask.ceo} Works", "mission": "", "home_region": homes[sum(map(ord, ask.ceo)) % len(homes)],
             "focus_market": "food"},
            {"type": "create_product", "name": f"{ask.ceo} Soup", "description": "", "market": "food", "tier": "economy", "target_price": 12,
             "units_per_day": 5},
            why=why,
        )
    return decision({"type": "launch_marketing", "amount": 20, "message": "Hello"}, why=why)


class FakeClaude:
    """`answer(ask)` gives (status, body), or a number of seconds to stay silent."""

    def __init__(self):
        self.asked: list[Ask] = []
        self.keys: set[str | None] = set()
        self.answer = lambda ask: said(sensible(ask))
        lock, outer = threading.Lock(), self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                ask = Ask(json.loads(self.rfile.read(int(self.headers["content-length"]))))
                with lock:
                    outer.asked.append(ask)
                    outer.keys.add(self.headers["x-api-key"] or (self.headers["authorization"] or "").removeprefix("Bearer "))
                reply = outer.answer(ask)
                if isinstance(reply, int | float):
                    time.sleep(reply)
                    self.close_connection = True
                    return
                content = json.dumps(reply[1]).encode()
                self.send_response(reply[0])
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(content)))
                self.send_header("retry-after-ms", "1")  # keeps the SDK's own retry short
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *_):
                pass

        class Server(ThreadingHTTPServer):
            daemon_threads, request_queue_size = True, 64

            def handle_error(self, *_):
                pass  # clients that gave up waiting

        self.server = Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def on(self, day):
        return [a for a in self.asked if a.day == day]


def restart():
    """What a new worker process starts with: no cached settings and no open connections."""
    db.get_engine().dispose()
    db.session_factory.cache_clear()
    db.get_engine.cache_clear()
    config.get_settings.cache_clear()


@pytest.fixture
def claude(world_id, monkeypatch):
    fake = FakeClaude()
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CHAOS_ANTHROPIC_BASE_URL", fake.url)
    monkeypatch.setenv("CHAOS_AI_RETRY_SECONDS", "0")
    monkeypatch.setenv("CHAOS_AI_PROVIDER", "anthropic")
    monkeypatch.setenv("CHAOS_ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("CHAOS_AI_DAILY_TOKEN_BUDGET", "100000000")
    monkeypatch.setenv("CHAOS_AI_TOTAL_COST_BUDGET_USD", "100000")
    restart()
    yield fake
    fake.close()


def run_until(world_id, day, hour):
    """Run every tick up to and including this hour."""
    while True:
        with transaction() as s:
            tick = s.get_one(World, world_id).current_tick
        if tick >= (day - 1) * 24 + hour:
            return
        assert runner.run_next_tick(world_id)


def rows(model, *where):
    with transaction() as s:
        return list(s.scalars(select(model).where(*where).order_by(model.id)))


def by_ceo(day):
    """The day's decision of every CEO, with its actions."""
    with transaction() as s:
        found = s.execute(
            select(Ceo.name, AgentDecision).join(Company, Company.ceo_id == Ceo.id).join(AgentDecision, AgentDecision.company_id == Company.id)
            .where(AgentDecision.day == day)
        ).all()
        return {name: (d, list(s.scalars(select(DecisionAction).where(DecisionAction.decision_id == d.id).order_by(DecisionAction.position))))
                for name, d in found}


def books_are_right(world_id):
    with transaction() as s:
        assert reconcile(s, world_id) == []
        assert impossible(s) == []


# --- twelve different entrepreneurs ---------------------------------------------------------------------------


def test_every_ceo_asks_for_itself_and_its_answer_is_carried_out(claude, world_id):
    run_until(world_id, 1, 6)
    assert len(claude.asked) == 12 == len({a.ceo for a in claude.asked})
    assert len({a.body["system"][1]["text"] for a in claude.asked}) == 12 and len({a.report["company"]["id"] for a in claude.asked}) == 12
    assert claude.keys == {KEY}
    for name, (row, actions) in by_ceo(1).items():
        assert (row.source, row.provider, row.model, row.used_fallback, row.error) == ("ai", "anthropic", "claude-opus-5-6", False, None)
        assert actions[0].parameters["name"] == f"{name} Works"
    calls = rows(AiCall, AiCall.category == "ceo")
    assert {(c.ok, c.usage_estimated, c.input_tokens, c.output_tokens, c.cost_usd) for c in calls} == {(True, False, 1000, 100, Decimal("0.006"))}
    assert sum(c.name.endswith(" Works") for c in rows(Company)) >= 10  # two may lose the race for the last studio in a region
    books_are_right(world_id)


def test_a_ceo_remembers_its_own_days_and_nobody_elses(claude, world_id):
    claude.answer = lambda ask: said(sensible(ask, why=f"Private thought of {ask.ceo} on day {ask.day}."))
    run_until(world_id, 1, 23)
    assert not any("Private thought" in a.text for a in claude.on(1))
    restart()  # memories live in the database, not in the worker
    run_until(world_id, 2, 23)
    restart()
    run_until(world_id, 3, 6)
    for day in (2, 3):
        assert len(claude.on(day)) == 12
        for ask in claude.on(day):
            thoughts = set(re.findall(r"Private thought of (\w+) on day (\d)", ask.text))
            assert thoughts == {(ask.ceo, str(d)) for d in range(1, day)}
            remembered = " ".join(m["memory"] for m in ask.data["your_memories"])
            assert f"Private thought of {ask.ceo} on day {day - 1}" in remembered


# --- answers that must not work ------------------------------------------------------------------------------


NEVER = {"type": "set_balance", "amount": 1_000_000}
UNUSABLE = {
    "not json": lambda ask: said("I would rather talk about the weather."),
    "cut off": lambda ask: said(json.dumps(sensible(ask))[:-25]),
    "only unknown actions": lambda ask: said(decision(NEVER, {"type": "execute_sql", "query": "update bank_accounts set balance = 1"})),
    "an extra field": lambda ask: said({**sensible(ask), "cash": 1_000_000}),
    "impossible amounts": lambda ask: said(decision({"type": "launch_marketing", "amount": -50, "message": ""}, {"type": "take_loan", "amount": 1e300, "term_days": 30})),
    "nothing": lambda ask: said(""),
}


@pytest.mark.parametrize("kind", UNUSABLE)
def test_an_unusable_answer_is_never_carried_out(claude, world_id, kind):
    claude.answer = UNUSABLE[kind]
    run_until(world_id, 1, 6)
    assert len(claude.asked) == 24 and sum(a.again for a in claude.asked) == 12  # asked once more, and told why
    for row, actions in by_ceo(1).values():
        assert row.source == "fallback" and row.used_fallback and row.provider == "mock" and row.error
        assert not {"set_balance", "execute_sql"} & {a.type for a in actions}
    calls = rows(AiCall, AiCall.provider == "anthropic")
    assert len(calls) == 24 and not any(c.ok for c in calls) and all(c.error and c.input_tokens == 1000 and not c.usage_estimated for c in calls)
    books_are_right(world_id)


def test_a_corrected_answer_counts_as_the_ceos_own(claude, world_id):
    claude.answer = lambda ask: said(sensible(ask)) if ask.again else said("{}")
    run_until(world_id, 1, 6)
    assert {(d.provider, d.used_fallback) for d, _ in by_ceo(1).values()} == {("anthropic", False)}
    assert Counter(c.ok for c in rows(AiCall)) == {True: 12, False: 12}


def test_a_ceo_cannot_touch_others_or_spend_what_it_does_not_have(claude, world_id):
    run_until(world_id, 1, 23)
    with transaction() as s:
        owner = {c.id: s.get_one(Ceo, c.ceo_id).name for c in s.scalars(select(Company))}
        product = {owner[p.company_id]: (p.id, p.price, p.production_target) for p in s.scalars(select(Product))}
        entity = {owner[c.id]: c.entity_id for c in s.scalars(select(Company))}
    attacks = {}

    def attack(ask):
        cash = float(ask.report["finance"]["cash"])
        victim = next(p for name, (p, *_) in sorted(product.items()) if name != ask.ceo)
        rival = ask.report["public"]["competitors"][0]["id"]
        attacks[ask.ceo] = decision(
            {"type": "set_price", "product_id": victim, "price": 5},
            {"type": "set_production", "product_id": victim, "units_per_day": 0},
            {"type": "discontinue_product", "product_id": victim},
            {"type": "invest_research", "product_id": victim, "amount": 10},
            {"type": "launch_marketing", "amount": round(cash * 3, 2), "message": ""},
            {"type": "propose_acquisition", "company_id": rival, "amount": round(cash * 3, 2), "message": ""},
            {"type": "pay_dividend", "amount": round(cash / 2, 2)},
            NEVER,
        )
        return said(attacks[ask.ceo])

    claude.answer = attack
    run_until(world_id, 2, 18)  # the takeover offers are turned down at their meetings
    assert len(attacks) == 12
    for name, (row, actions) in by_ceo(2).items():
        assert not row.used_fallback and len(actions) == 8
        assert {a.status for a in actions} <= {"rejected", "failed"}, (name, [(a.type, a.status, a.detail) for a in actions])
        assert all(a.detail for a in actions)
        paid = rows(Transaction, Transaction.payer_entity_id == entity[name], Transaction.tick == 24 + 6, Transaction.kind != "materials")  # those feed the standing target
        assert not paid, [(t.kind, t.amount) for t in paid]
    with transaction() as s:
        assert {owner[p.company_id]: (p.id, p.price, p.production_target) for p in s.scalars(select(Product).where(Product.status == "active"))} == product
        assert s.scalar(select(func.count()).select_from(Loan)) == 0
    books_are_right(world_id)


# --- a service that fails -------------------------------------------------------------------------------------


FAILURES = {  # what the server does, and what the stored reason must say
    "401": (lambda ask: error(401, "authentication_error"), "not authorised"),
    "403": (lambda ask: error(403, "permission_error"), "not authorised"),
    "404": (lambda ask: error(404, "not_found_error"), "unknown model"),
    "no credit": (lambda ask: error(400, "invalid_request_error"), "API error 400"),
    "429": (lambda ask: error(429, "rate_limit_error"), "rate limited"),
    "500": (lambda ask: error(500, "api_error"), "API error 500"),
    "529": (lambda ask: error(529, "overloaded_error"), "API error 529"),
    "silence": (lambda ask: 1.5, "timed out"),
    "hang up": (lambda ask: 0, "no connection"),
    "not the api": (lambda ask: (200, {"hello": "world"}), ""),
    "refusal": (lambda ask: said("", stop="refusal"), "refusal"),
    "schema": (lambda ask: said("", stop="schema_enforcement_failed"), "schema_enforcement_failed"),
    "too long": (lambda ask: said('{"decision_type": "gro', stop="max_tokens"), "max_tokens"),
}


@pytest.mark.parametrize("kind", FAILURES)
def test_a_failing_service_leaves_the_world_running(claude, world_id, kind, monkeypatch, caplog):
    claude.answer, reason = FAILURES[kind]
    if kind == "silence":
        monkeypatch.setenv("CHAOS_AI_TIMEOUT_SECONDS", "0.3")
        restart()
    caplog.set_level(logging.DEBUG)
    run_until(world_id, 1, 12)
    decisions = by_ceo(1)
    assert len(decisions) == 12
    for row, actions in decisions.values():
        assert row.source == "fallback" and row.used_fallback and row.provider == "mock" and row.model != "claude-opus-5-6"
        assert row.error and reason in row.error
        assert actions and all(a.status != "pending" for a in actions)
    assert any(c.established for c in rows(Company))
    calls = rows(AiCall, AiCall.provider == "anthropic")
    assert len(calls) >= 12 and not any(c.ok for c in calls)
    assert len(claude.asked) <= 12 * 4  # retries are bounded
    if kind in ("401", "403", "404", "no credit", "429", "500", "529"):
        assert {(c.input_tokens, c.output_tokens, c.cost_usd) for c in calls} == {(0, 0, 0)}  # nothing was used, so nothing is shown
    assert {c.usage_estimated for c in calls} == {kind in ("silence", "hang up")}  # a guess is never passed off as a measurement
    stored = " ".join(str(v) for row in [*calls, *(d for d, _ in decisions.values()), *rows(AgentMemory)] for v in vars(row).values())
    assert KEY not in stored and "integration-secret" not in stored
    assert KEY not in caplog.text and "integration-secret" not in caplog.text
    books_are_right(world_id)


def test_the_ceos_return_to_claude_when_the_service_does(claude, world_id):
    claude.answer = lambda ask: error(529, "overloaded_error") if ask.day == 1 else said(decision({"type": "launch_marketing", "amount": 10, "message": ""}))
    run_until(world_id, 2, 6)
    assert {d.used_fallback for d, _ in by_ceo(1).values()} == {True}
    assert {(d.provider, d.used_fallback) for d, _ in by_ceo(2).values()} == {("anthropic", False)}


def test_a_day_without_a_new_answer_is_marked_and_costs_nothing(claude, world_id, monkeypatch):
    monkeypatch.setenv("CHAOS_CEO_THINK_EVERY_DAYS", "3")
    restart()
    run_until(world_id, 4, 6)
    cached = [(day, name, d, actions) for day in (2, 3) for name, (d, actions) in by_ceo(day).items() if d.source == "cached"]
    assert len(cached) >= 12
    for day, name, row, actions in cached:
        assert actions == [] and "day 1" in row.reasoning_summary and not row.used_fallback
        assert not [a for a in claude.on(day) if a.ceo == name]
    with transaction() as s:
        asked = s.scalar(select(func.count()).select_from(AiCall))
    assert asked == len(claude.asked)  # no call is recorded that was not made
    assert {d.source for d, _ in by_ceo(4).values()} == {"ai"}


def test_a_spent_budget_stops_the_calls_and_not_the_world(claude, world_id, monkeypatch):
    monkeypatch.setenv("CHAOS_AI_TOTAL_COST_BUDGET_USD", "0.5")
    restart()
    claude.answer = lambda ask: said(sensible(ask), output_tokens=5000)  # ten cents each
    run_until(world_id, 2, 6)
    with transaction() as s:
        assert s.scalar(select(func.sum(AiCall.cost_usd))) <= Decimal("0.5")
    assert 0 < len(claude.asked) < 12
    late = by_ceo(2).values()
    assert len(late) == 12 and all(d.used_fallback and "budget" in d.error for d, _ in late)


# --- without Claude -------------------------------------------------------------------------------------------


def no_network(monkeypatch):
    """Any connection made from Python fails and is noted. PostgreSQL is reached through libpq and is not affected."""
    tried = []

    def refuse(self, address, *_):
        tried.append(address)
        raise OSError("network access in a test that allows none")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    return tried


def test_mock_mode_runs_without_any_network(claude, world_id, monkeypatch):
    monkeypatch.setenv("CHAOS_AI_PROVIDER", "mock")  # even when a key is there
    restart()
    tried = no_network(monkeypatch)
    run_until(world_id, 3, 23)
    assert tried == [] and claude.asked == []
    decisions = rows(AgentDecision)
    assert len(decisions) == 36 and {(d.source, d.provider, d.used_fallback) for d in decisions} == {("mock", "mock", False)}
    assert {(c.provider, c.input_tokens, c.output_tokens, c.cost_usd) for c in rows(AiCall)} == {("mock", 0, 0, 0)}
    books_are_right(world_id)


def test_without_a_key_nothing_is_sent_and_every_decision_is_marked(claude, world_id, monkeypatch):
    monkeypatch.setenv("CHAOS_ANTHROPIC_API_KEY", "")
    restart()
    run_until(world_id, 1, 6)
    assert claude.asked == []
    assert all(d.used_fallback and d.provider == "mock" and d.error for d, _ in by_ceo(1).values())


def test_only_the_configured_key_is_used(claude, world_id, monkeypatch):
    """A key that happens to be on the computer for another program must not be billed for Novara."""
    monkeypatch.delenv("CHAOS_ANTHROPIC_API_KEY")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api03-of-another-program")
    restart()
    run_until(world_id, 1, 6)
    assert claude.asked == [] and claude.keys == set()


# --- everything at once ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("seed", [1, 2])
def test_the_books_balance_after_good_bad_and_failed_answers(claude, world_id, seed, monkeypatch):
    monkeypatch.setenv("CHAOS_AI_TIMEOUT_SECONDS", "0.5")
    restart()
    bad = [*UNUSABLE.values(), *(answer for answer, _ in FAILURES.values())]

    def answer(ask):
        rng = random.Random(f"{seed} {ask.ceo} {ask.day} {ask.again}")
        return said(sensible(ask)) if rng.random() < 0.5 else rng.choice(bad)(ask)

    claude.answer = answer
    seen = defaultdict(int)
    for day in range(1, 5):
        run_until(world_id, day, 23)
        books_are_right(world_id)
        decided = by_ceo(day)
        assert len(decided) == len([c for c in rows(Company) if c.status in ("active", "distressed") or c.closed_day == day])
        for row, _ in decided.values():
            seen[row.provider, row.used_fallback] += 1
            assert (row.provider == "mock") == row.used_fallback == bool(row.error)
    assert set(seen) == {("anthropic", False), ("mock", True)}
