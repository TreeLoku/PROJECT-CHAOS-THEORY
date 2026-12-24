"""The real AI test, run against a local stand-in for the Claude API: the whole path from the tick to the HTTP request."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from sqlalchemy import select

from chaos import cli
from chaos.ai_check import ai_check
from chaos.config import get_settings
from chaos.db import transaction
from chaos.models import AgentDecision, AiCall, World

KEY = "sk-ant-api03-stand-in-key"
USAGE = {"input_tokens": 6000, "output_tokens": 1500, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 0}


def answer(prompt: str) -> dict:
    report = json.JSONDecoder().raw_decode(prompt, prompt.index('{"'))[0]["report"]
    actions = []
    if not report["company"]["established"]:
        region = report["public"]["vacant_properties"][0]["region"]
        actions = [{"type": "establish_company", "name": f"Venture {report['company']['id']}", "mission": "", "home_region": region, "focus_market": "food"}]
    return {"decision_type": "growth", "reasoning_summary": "Start.", "expected_outcome": "Sales.", "risk_assessment": "low", "actions": actions}


@pytest.fixture
def claude(database, monkeypatch):
    """A local Claude API. `status` 200 answers; anything else is returned as an error."""
    state = {"status": 200, "requests": []}

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.headers["authorization"] != f"Bearer {KEY}":
                return self._send(401, {"type": "error", "error": {"type": "authentication_error", "message": f"invalid {self.headers["authorization"]}"}})
            return self._send(200, {"type": "model", "id": "claude-opus-5-6", "display_name": "x", "created_at": "2026-01-01T00:00:00Z"})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            state["requests"].append(body)
            if state["status"] != 200:
                return self._send(state["status"], {"type": "error", "error": {"type": "invalid_request_error", "message": "no credit left"}})
            text = json.dumps(answer(body["messages"][0]["content"]))
            return self._send(200, {
                "id": "msg", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "stop_reason": "end_turn", "stop_sequence": None,
                "content": [{"type": "text", "text": text}], "usage": USAGE,
            })

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("CHAOS_ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    for name in ("AI_PROVIDER", "AI_NEWS", "CEO_THINK_EVERY_DAYS", "AI_FALLBACK", "AI_TOTAL_COST_BUDGET_USD", "AI_DAILY_TOKEN_BUDGET"):
        monkeypatch.setenv(f"CHAOS_{name}", "1" if "EVERY" in name or "BUDGET" in name else "mock" if name != "AI_NEWS" else "false")  # restored afterwards
    monkeypatch.setenv("CHAOS_ANTHROPIC_API_KEY", KEY)
    yield state
    server.shutdown()
    server.server_close()
    get_settings.cache_clear()


def stored(model):
    with transaction() as session:
        rows = list(session.scalars(select(model)))
        session.expunge_all()
        return rows


def test_twelve_ceos_with_real_requests(claude, capsys, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "Authorization: Bearer sk-ant-someone-elses")
    assert ai_check(days=2, max_cost=10, model=None)
    out = capsys.readouterr().out
    assert "PASSED: 12 of 12" in out and "reconciled" in out and "168,000 in" in out and KEY not in out
    decisions, calls = stored(AgentDecision), stored(AiCall)
    assert [d.source for d in decisions] == ["ai"] * 24
    assert {(c.input_tokens, c.output_tokens, c.cache_read_tokens, c.usage_estimated) for c in calls} == {(7000, 1500, 1000, False)}
    assert [w.status for w in stored(World)] == ["archived"]
    prompts = [json.dumps([r["system"], r["messages"]]) for r in claude["requests"]]
    assert len(set(prompts)) == 24  # no two CEOs, and no two days, get the same request
    assert sum('\\"your_memories\\":[]' in p for p in prompts) == 12  # none on day 1, some for everyone on day 2


def test_the_spending_cap_holds(claude, capsys):
    assert not ai_check(days=2, max_cost=0.6, model=None)
    out = capsys.readouterr().out
    assert 0 < sum(c.cost_usd for c in stored(AiCall)) <= 0.6
    assert {d.source for d in stored(AgentDecision)} == {"ai", "fallback"}
    assert "NOT PASSED" in out and "Books: reconciled" in out


def test_failures_are_reported_as_failures(claude, capsys):
    claude["status"] = 400
    assert not ai_check(days=1, max_cost=3, model=None)
    out = capsys.readouterr().out
    assert "NOT PASSED: 0 of 12" in out and "no credit left" in out and "Model that answered: none" in out
    assert {d.source for d in stored(AgentDecision)} == {"fallback"}


@pytest.mark.parametrize(("key", "text"), [("", "No API key is set"), ("sk-ant-api03-wrong", "The API key was refused")])
def test_nothing_is_spent_without_a_working_key(claude, monkeypatch, capsys, key, text):
    monkeypatch.setenv("CHAOS_ANTHROPIC_API_KEY", key)
    assert not ai_check(days=1, max_cost=3, model=None)
    out = capsys.readouterr().out
    assert "NOT TESTED" in out and text in out and "wrong" not in out
    assert claude["requests"] == [] and stored(World) == []


@pytest.mark.parametrize("cap", ["inf", "nan", "0", "-1", "lots"])
def test_the_cap_must_be_a_real_amount(monkeypatch, cap):
    monkeypatch.setattr("sys.argv", ["chaos", "ai-check", "--max-cost", cap])
    with pytest.raises(SystemExit):
        cli.main()
