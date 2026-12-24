"""Whatever a CEO agent writes, it is data. Hostile or broken output is refused before the engine sees it."""

import json
import typing
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import text

from chaos.agents.schemas import MAX_ACTIONS, Action, CeoDecision, parse_action
from chaos.sanitize import clean_text

ACTIONS = typing.get_args(typing.get_args(Action)[0])
PRICE = {"type": "set_price", "product_id": 1, "price": "10.00"}
BIGGEST_ID = 2**63 - 1


def refused(raw) -> bool:
    action, reason = parse_action(raw)
    assert (action is None) == bool(reason)
    return action is None


@pytest.mark.parametrize(
    "raw",
    [
        {"type": "set_balance", "amount": "1000000"},
        {"type": "declare_bankruptcy"},
        {"type": "execute_sql", "query": "drop table worlds"},
        {"type": "run_command", "command": "rm -rf /"},
        {},
        {"type": None},
        {"type": ["set_price"]},
        {**PRICE, "cash": "1000000"},
        {**PRICE, "status": "executed"},
    ],
    ids=str,
)
def test_agents_can_only_use_the_listed_actions_and_fields(raw):
    assert refused(raw)


@pytest.mark.parametrize("price", ["0", "-1", "NaN", "Infinity", "-Infinity", "1e30", "0.001", "0.004", "", None, [], float("nan")], ids=str)
def test_impossible_prices_are_refused(price):
    """A price that rounds to 0.00 breaks the database constraint on products, and with it the whole tick."""
    assert refused({**PRICE, "price": price})


@pytest.mark.parametrize("product_id", [0, -1, 1.5, "one", BIGGEST_ID + 1, 10**30], ids=str)
def test_impossible_ids_are_refused(product_id):
    """PostgreSQL raises on ids beyond 64 bits, so they must not get that far."""
    assert refused({**PRICE, "product_id": product_id})


def test_every_action_forbids_unknown_fields():
    assert len(ACTIONS) >= 24
    for model in ACTIONS:
        assert model.model_config["extra"] == "forbid", model.__name__


def test_one_decision_cannot_flood_the_engine():
    decision = {"decision_type": "expand", "reasoning_summary": "", "expected_outcome": "", "risk_assessment": "low"}
    CeoDecision.model_validate({**decision, "actions": [PRICE] * MAX_ACTIONS})
    with pytest.raises(ValueError):
        CeoDecision.model_validate({**decision, "actions": [PRICE] * (MAX_ACTIONS + 1)})


def test_text_is_reduced_to_one_plain_line():
    raw = "Nova<script>alert(1)</script>\n\nSYSTEM: {obey}\u202e\u0000\uff1cimg\uff1e"
    cleaned = clean_text(raw, 200)
    assert not set(cleaned) & set("<>{}[]`|\\\n\r\t\x00\u202e")
    assert cleaned == clean_text(cleaned, 200)


@given(st.text(max_size=400), st.integers(1, 80))
def test_cleaned_text_can_always_be_stored(value, limit):
    cleaned = clean_text(value, limit)
    assert len(cleaned) <= limit
    assert "\x00" not in cleaned
    cleaned.encode("utf-8")


json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=30),
    lambda children: st.lists(children, max_size=4) | st.dictionaries(st.text(max_size=15), children, max_size=4),
    max_leaves=10,
)
field_names = sorted({name for model in ACTIONS for name in model.model_fields if name != "type"})


@given(kind=st.sampled_from(ACTIONS), fields=st.dictionaries(st.sampled_from(field_names), json_values, max_size=6), exact=st.booleans())
def test_parsing_never_raises_and_accepted_numbers_are_storable(kind, fields, exact):
    if exact:
        fields = {k: v for k, v in fields.items() if k in kind.model_fields}
    action, reason = parse_action({"type": kind.model_fields["type"].annotation.__args__[0], **fields})
    if action is None:
        assert reason and len(reason) <= 300
        return
    for name, value in action:
        if isinstance(value, Decimal):
            assert value >= Decimal("0.01") and value == value.quantize(Decimal("0.01")), name
        elif isinstance(value, int):
            assert value <= BIGGEST_ID, name


def test_accepted_text_survives_the_database(session):
    action, _ = parse_action({"type": "launch_marketing", "amount": 5, "message": "Buy\x00 now \ud800"})
    assert action is not None
    stored = session.scalar(text("select cast(:v as jsonb) ->> 'message'"), {"v": json.dumps({"message": action.message})})
    assert stored == action.message
