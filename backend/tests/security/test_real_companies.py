"""Real companies are a backdrop. Nothing that people can read may make a claim about one or let one act."""

import json
import re

import pytest
from sqlalchemy import text

from chaos.agents import service
from chaos.agents.providers.base import Reply
from chaos.agents.providers.mock import MockCeoProvider
from chaos.agents.schemas import parse_action
from chaos.db import transaction
from chaos.engine import actions
from chaos.engine.context import Context
from chaos.engine.refusal import Refused
from chaos.models import World
from chaos.rng import rng_for
from chaos.worker import runner
from chaos.world.names import real_names

REPORT = {"public": {
    "markets": [{"brands": [{"name": n} for n in ("IKEA", "H&M", "Albert Heijn", "Apple", "Lidl", "Rituals")]}],
    "suppliers": [{"name": "Cargill"}, {"name": "Stora Enso"}],
}}
# The ways a language model or a person would ordinarily write these names.
SPELLINGS = ["Ikea", "ikea", "IKEAs", "Ikea's", "IKEA-style", "Ikéa", "I.K.E.A.", "H&M", "h&m", "H & M", "H and M", "lidl", "Lidl24", "Apple",
             "Albert-Heijn", "AlbertHeijn", "albert heijn", "cargill", "Cargill's", "StoraEnso", "Stora-Enso"]
MENTIONS = ["This is about IKEA", "this is about ikea", "IKEAs are mentioned", "cargill is mentioned", "H and M is mentioned", "Lidl24 is mentioned"]
# Everything the dashboard shows, apart from the names of the brands and suppliers themselves and the purchases from them.
PUBLIC = ["events.title", "events.description", "news_articles.headline", "news_articles.body", "companies.name", "companies.mission",
          "companies.strategy", "companies.goals", "products.name", "products.description", "markets.name", "markets.description",
          "proposals.message", "agent_decisions.reasoning_summary", "agent_decisions.expected_outcome", "agent_memories.content",
          "decision_actions.detail"]


@pytest.mark.parametrize("name", SPELLINGS)
def test_a_real_name_is_taken_out_of_prose_however_it_is_spelled(name):
    answer = {"decision_type": "growth", "reasoning_summary": f"We know that {name} is mentioned here.", "expected_outcome": "", "risk_assessment": "low",
              "actions": [{"type": "set_strategy", "strategy": f"Tell everyone that {name} is mentioned here.", "goals": []}]}
    decision, problem = service.check(answer, REPORT)
    assert decision, problem
    assert name not in decision.reasoning_summary and name not in decision.actions[0]["strategy"]


@pytest.mark.parametrize("sentence", ["An apple a day keeps us healthy.", "Our daily rituals matter.", "We sell pineapples and applesauce."])
def test_ordinary_words_are_left_alone(sentence):
    answer = {"decision_type": "growth", "reasoning_summary": sentence, "expected_outcome": "", "risk_assessment": "low", "actions": []}
    assert service.check(answer, REPORT)[0].reasoning_summary == sentence


@pytest.mark.parametrize("name", SPELLINGS)
def test_no_company_can_trade_under_a_real_name(name, session, world_id):
    ctx = Context(session, session.get_one(World, world_id), 6)
    action, problem = parse_action({"type": "establish_company", "name": f"{name} Best", "mission": "", "home_region": "solhaven", "focus_market": "food"})
    assert action, problem
    with pytest.raises(Refused):
        actions.HANDLERS[action.type](ctx, ctx.live_companies[0], action)


class NameDropper:
    """Runs its company like the offline CEOs, but talks about real companies wherever it can, and breaks its supply contracts."""

    name = "test"

    def decide(self, brief, feedback=None):
        data = json.loads(json.dumps(MockCeoProvider().decide(brief, feedback).data))
        rng = rng_for(1, "name-dropping", brief.day, brief.persona.name)
        data["reasoning_summary"], data["expected_outcome"] = rng.choice(MENTIONS), rng.choice(MENTIONS)
        for action in data["actions"]:
            for key in {"mission", "description", "message", "strategy"} & set(action):
                action[key] = rng.choice(MENTIONS)
        supplier = rng.choice(brief.report["public"]["suppliers"])["id"]
        data["actions"] = [
            *data["actions"][:5],
            {"type": "set_strategy", "strategy": rng.choice(MENTIONS), "goals": [rng.choice(MENTIONS)]},
            {"type": "negotiate_supplier", "supplier_id": supplier, "discount_pct": rng.choice([1, 30]), "daily_volume": 900, "term_days": 30},
        ]
        return Reply("test", "name-dropping", data)


@pytest.mark.parametrize("ceos", ["offline", "name-dropping"])
def test_nothing_people_can_read_is_about_a_real_company(ceos, world_id, monkeypatch):
    if ceos == "name-dropping":
        monkeypatch.setattr(service, "configured_provider", lambda settings: NameDropper())
    for _ in range(24 * 10):
        assert runner.run_next_tick(world_id)
    found = {}
    with transaction() as s:
        names = "|".join(re.escape(n) for n in real_names(s, world_id))
        pattern = re.compile(rf"(?<!\w)(?:{names}|H and M)", re.IGNORECASE)
        for place in PUBLIC:
            table, column = place.split(".")
            values = [v for (v,) in s.execute(text(f"select {column}::text from {table} where {column} is not null")) if pattern.search(v)]
            if values:
                found[place] = (len(values), values[0][:120])
    assert not found
