import json
from decimal import Decimal

import anthropic
import httpx2
import pytest

from chaos.agents.brief import Brief, Persona
from chaos.agents.providers.claude import ClaudeCeoProvider, ClaudeJson
from chaos.agents.schemas import CeoDecision, parse_action
from chaos.config import Settings
from chaos.world.catalog import CEOS

KEY = "sk-ant-api03-very-secret_value"
ANSWER = {
    "decision_type": "strategy_change", "reasoning_summary": "Focus.", "expected_outcome": "Growth.",
    "risk_assessment": "low",
    "actions": [
        {"type": "set_strategy", "strategy": "Focus", "goals": [], "focus_market": None},
        {"type": "set_price", "product_id": 4, "price": 12.35},
        {"type": "set_price", "product_id": 4, "price": None},
    ],
}
BRIEF = Brief(seed=1, day=2, persona=Persona(**CEOS[0]._asdict()), report={"day": 2})


def message(text="", stop="end_turn", model="claude-opus-5-6", **usage):
    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": model, "stop_reason": stop,
        "stop_sequence": None,
        "content": [{"type": "thinking", "thinking": "", "signature": "x"}, {"type": "text", "text": text}],
        "usage": {"input_tokens": 1000, "output_tokens": 100, **usage},
    }


def provider(*responses, model="claude-opus-5-6"):
    """A provider whose HTTP layer replays `responses`: (status, body) pairs or exceptions."""
    queue, seen = list(responses), []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append((request, json.loads(request.content)))
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return httpx2.Response(item[0], json=item[1])

    settings = Settings(_env_file=None, anthropic_api_key=KEY, ceo_model=model)
    client = anthropic.Anthropic(
        api_key=KEY, max_retries=0, http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle))
    )
    return ClaudeCeoProvider(settings, ClaudeJson(settings, client, sleep=lambda seconds: None)), seen


def api_error(status, text, kind="invalid_request_error"):
    return status, {"type": "error", "error": {"type": kind, "message": text}}


def test_success_is_parsed_and_priced():
    ceo, seen = provider((200, message(json.dumps(ANSWER), cache_read_input_tokens=2000, cache_creation_input_tokens=400)))
    reply = ceo.decide(BRIEF)
    assert reply.error is None and reply.provider == "anthropic"
    assert (reply.input_tokens, reply.output_tokens) == (3400, 100)
    assert reply.cost_usd == Decimal("0.008400")  # 1000*4 + 100*20 + 2000*0.2 + 400*5, per million
    decision = CeoDecision.model_validate(reply.data)
    parsed = [parse_action(a)[0] for a in decision.actions]
    assert parsed[0].focus_market is None and str(parsed[1].price) == "12.35"
    assert parsed[2] is None  # a null for a required field is still refused

    body = seen[0][1]
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["fallbacks"] == "default"
    assert not {"temperature", "top_p", "top_k", "tool_choice", "thinking"} & set(body)
    assert all(part["cache_control"] for part in body["system"]) and len(body["system"]) == 2


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_unfinished_answers_are_refused_but_billed(stop):
    ceo, _ = provider((200, message(json.dumps(ANSWER), stop=stop)))
    reply = ceo.decide(BRIEF)
    assert reply.data is None and stop in reply.error and reply.retryable
    assert reply.cost_usd > 0


@pytest.mark.parametrize("text", ["", "no json here", '{"actions": [', "[1, 2]", '{"a": ' * 5000])
def test_malformed_json_is_an_error(text):
    ceo, _ = provider((200, message(text)))
    reply = ceo.decide(BRIEF)
    assert reply.data is None and reply.error and reply.retryable


@pytest.mark.parametrize(
    "failure",
    [
        api_error(401, f"invalid x-api-key {KEY}", "authentication_error"),
        api_error(403, "no access", "permission_error"),
        api_error(404, "model: nope", "not_found_error"),
        api_error(400, "credit balance is too low"),
        httpx2.ReadTimeout("slow"),
    ],
)
def test_failures_never_raise_or_leak_the_key(failure):
    ceo, seen = provider(failure)
    reply = ceo.decide(BRIEF)
    assert reply.data is None and reply.retryable is False
    assert len(seen) == 1
    assert "sk-ant" not in reply.error and "secret" not in reply.error


@pytest.mark.parametrize(
    "busy", [api_error(429, "slow down", "rate_limit_error"), api_error(529, "overloaded", "overloaded_error"), httpx2.ConnectError(f"refused {KEY}")]
)
def test_a_busy_api_is_tried_again_for_a_limited_time(busy):
    ceo, seen = provider(busy, busy, (200, message(json.dumps(ANSWER))))
    assert ceo.decide(BRIEF).data and len(seen) == 3
    ceo, seen = provider(*[busy] * 30)
    reply = ceo.decide(BRIEF)
    assert reply.data is None and not reply.retryable and 3 < len(seen) < 15
    assert "sk-ant" not in reply.error and "secret" not in reply.error
    assert (reply.input_tokens, reply.cost_usd, reply.usage_estimated) == (0, 0, False)


def test_without_a_key_nothing_is_sent_and_the_reason_is_plain():
    for key in (None, "", "  "):
        reply = ClaudeCeoProvider(Settings(_env_file=None, anthropic_api_key=key)).decide(BRIEF)
        assert reply.error == "no API key is set (CHAOS_ANTHROPIC_API_KEY)" and not reply.retryable


def test_refused_schema_is_dropped_once_and_remembered():
    ok = (200, message(f"```json\n{json.dumps(ANSWER)}\n```"))
    ceo, seen = provider(api_error(400, "output_config.format.schema: too complex"), ok, ok)
    assert ceo.decide(BRIEF).data and ceo.decide(BRIEF).data
    assert ["format" in body["output_config"] for _, body in seen] == [True, False, False]
    texts = [body["messages"][0]["content"] for _, body in seen]
    assert ["units_per_day" in t.split("The schema your JSON object must follow")[-1] and "must follow" in t for t in texts] == [False, True, True]


def test_an_abandoned_call_counts_at_its_worst_case():
    lost = provider(httpx2.ReadTimeout("slow"))[0].decide(BRIEF)
    never_made = provider(*[httpx2.ConnectError("refused")] * 30)[0].decide(BRIEF)
    assert (lost.usage_estimated, never_made.usage_estimated) == (True, False)
    assert lost.output_tokens >= 16000 and lost.cost_usd > Decimal("0.3")
    assert (never_made.output_tokens, never_made.cost_usd) == (0, 0)


def test_refusal_fallback_is_billed_per_model():
    runs = [
        {"type": "message", "model": "claude-opus-5-6", "input_tokens": 1000, "output_tokens": 0,
         "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "cache_creation": None},
        {"type": "fallback_message", "model": "claude-opus-4-8", "input_tokens": 1000, "output_tokens": 100,
         "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "cache_creation": None},
    ]
    ceo, _ = provider((200, message(json.dumps(ANSWER), model="claude-opus-4-8", iterations=runs)))
    reply = ceo.decide(BRIEF)
    assert reply.model == "claude-opus-4-8"
    assert reply.input_tokens == 2000 and reply.cost_usd == Decimal("0.011500")


def test_older_and_unknown_models():
    ceo, seen = provider((200, message(json.dumps(ANSWER), model="claude-haiku-4-5-20251001")), model="claude-haiku-4-5")
    assert ceo.decide(BRIEF).cost_usd == Decimal("0.001500")
    assert "effort" not in seen[0][1]["output_config"] and "fallbacks" not in seen[0][1]
    ceo, _ = provider((200, message(json.dumps(ANSWER), model="future")), model="future")
    assert ceo.decide(BRIEF).cost_usd == Decimal("0.015000")
