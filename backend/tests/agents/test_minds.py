"""The CEOs' inner life: what a day does to them, and what that does to their decisions."""

from collections import Counter

import pytest
from sqlalchemy import select, text

from chaos.agents import memory, minds
from chaos.agents.brief import PastAction, PastDecision
from chaos.agents.characters import CHARACTERS, character_of, chemistry
from chaos.agents.minds import EVENINGS, MORNINGS, Feeling, Goal, Mind, Needs, adapt, label_of
from chaos.agents.schemas import CeoDecision, parse_action
from chaos.agents.strategist import Strategist
from chaos.agents.styles import STYLES, style_of
from chaos.models import Agent, Company
from chaos.world import catalog

from .reports import brief, running_report
from .test_memory import Lab
from .test_strategist import NAMES, among_rivals, shelf

PROFILES = {p.name: p for p in catalog.CEOS}


@pytest.fixture
def lab(session):
    lab = Lab(session)
    ctx = lab.ctx(1)
    for i, company in enumerate(lab.companies):
        company.established, company.home_region_id = True, sorted(ctx.regions)[i % 5]
    session.flush()
    return lab


def nights(lab, days, profit=20.0, cash=10_000.0, start=1):
    for day in range(start, start + days):
        for i, company in enumerate(lab.companies):
            lab.finance(company, day, profit if not callable(profit) else profit(i), cash if not callable(cash) else cash(i))
        lab.close(day)
    return [Mind.model_validate(a.mind) for a in lab.agents]


def decide(name, report, mind, **changes):
    return Strategist(brief(name, report, mind=mind.model_dump(mode="json"), **changes)).decide()


def goal(kind, company_id=None, **changes):
    return Goal(**{"kind": kind, "label": "Something", "why": "Because", "company_id": company_id, "started_day": 15, "due_day": 40,
                   "start_value": 0, "target_value": 1, "value": 0, **changes})


def toward(company_id, feeling):
    return Feeling(company_id=company_id, ceo="Rival", feeling=feeling, label=label_of(feeling), why="", day=1)


# The people


def test_every_ceo_is_someone():
    assert set(CHARACTERS) == set(STYLES) == {p.archetype for p in catalog.CEOS}
    assert len({c.hobby for c in CHARACTERS.values()}) == 12
    assert {c.coping for c in CHARACTERS.values()} == {"fight", "withdraw", "reach_out", "dig_in", "gamble"}
    for c in CHARACTERS.values():
        assert set(c.loves) <= set(EVENINGS) | set(MORNINGS)
    assert chemistry(PROFILES["Elena"], PROFILES["Ethan"]) > 0 > chemistry(PROFILES["Isabella"], PROFILES["Charlotte"])
    assert all(chemistry(a, b) == chemistry(b, a) for a in catalog.CEOS for b in catalog.CEOS)


# A night


def test_a_first_night_gives_everyone_a_life(lab):
    after = nights(lab, 1)
    for one, company in zip(after, lab.companies, strict=True):
        assert one.day == 1 and one.goal and one.goal.started_day == 2
        assert len(one.thoughts) >= 2 and len(one.feelings) == 11
        assert company.id not in {f.company_id for f in one.feelings}
        assert [h.day for h in one.history] == [1]
    assert len({one.goal.kind for one in after}) >= 4


def test_private_life_is_consistent(lab):
    together = 0
    ceo_ids = {c.id: c.ceo_id for c in lab.companies}
    for day in range(1, 13):
        after = dict(zip([c.id for c in lab.companies], nights(lab, 1, start=day), strict=True))
        for company_id, one in after.items():
            assert len(one.today) == 2
            morning, evening = one.today
            assert 6 <= morning.start_hour < morning.end_hour <= 8 and 19 <= evening.start_hour < evening.end_hour <= 23
            for o in one.today:
                kind = o.place.split(":")[0]
                assert kind in ("home", "arcade", "park", "property")
                if kind == "home":
                    assert o.place == f"home:ceo:{ceo_ids[company_id]}"
            if evening.with_company_id:
                together += 1
                theirs = after[evening.with_company_id].today[1]
                assert theirs.with_company_id == company_id
                assert (theirs.place, theirs.start_hour, theirs.end_hour, theirs.activity) == (evening.place, evening.start_hour, evening.end_hour, evening.activity)
    assert together >= 12


def test_bad_weeks_and_good_weeks_feel_different(lab):
    after = nights(lab, 10, profit=lambda i: 150 if i % 2 else -400, cash=lambda i: 30_000 if i % 2 else 300)
    good, bad = after[1::2], after[::2]
    assert max(m.stress for m in good) < min(m.stress for m in bad)
    assert not {m.mood for m in bad} & {"cheerful", "confident"}
    assert sum(m.mood in ("angry", "worried", "gloomy", "tired") for m in bad) >= 3 > sum(m.mood in ("angry", "worried", "gloomy") for m in good)
    assert {"reserve", "debt_free"} & {m.goal.kind for m in bad}


def test_equal_seeds_live_equal_lives(session):
    """Names count, database ids do not: the second world has other ids."""

    def life():
        lab = Lab(session)
        ctx = lab.ctx(1)
        for company in lab.companies:
            company.established, company.home_region_id = True, min(ctx.regions)
        session.flush()
        names = {c.id: ctx.ceos[c.ceo_id].name for c in lab.companies}
        result = [(m.mood, m.energy, m.stress, m.thoughts, m.goal.kind, m.goal.label, [(o.activity, names.get(o.with_company_id)) for o in m.today],
                   [(f.ceo, f.feeling) for f in m.feelings]) for m in nights(lab, 6)]
        session.rollback()
        return list(names), result

    (first_ids, first), (second_ids, second) = life(), life()
    assert first_ids != second_ids
    assert first == second


def test_what_people_do_to_each_other_is_felt(lab):
    before = nights(lab, 1)
    a, b, c = lab.companies[:3]
    lab.decide(0, 2, ("propose_acquisition", {"company_id": b.id, "amount": "100"}), ("visit_business", {"company_id": c.id, "purpose": "network"}))
    after = nights(lab, 1, start=2)
    assert after[1].toward(a.id) < before[1].toward(a.id) - 5
    assert after[2].toward(a.id) > before[2].toward(a.id) + 3
    assert after[0].toward(c.id) > before[0].toward(c.id) + 3
    marcus = lab.ctx(1).ceos[a.ceo_id].name
    assert next(f.why for f in after[1].feelings if f.company_id == a.id) == f"{marcus} tried to buy my company"


@pytest.mark.parametrize("status", ["executed", "rejected", "failed"])
def test_malformed_actions_leave_the_night_alone(lab, session, caplog, status):
    nights(lab, 1)
    junk = [[1], {"id": 1}, "1", None, 1.5, 10**30]
    lab.decide(0, 2, *((kind, {"company_id": x, "product_id": x, "purpose": x, "amount": x})
                       for kind in ("visit_business", "propose_acquisition", "set_price", "propose_partnership") for x in junk),
               *(("visit_business", {"company_id": x, "purpose": "network"}) for x in junk))
    session.flush()
    session.execute(text("update decision_actions set status = :s"), {"s": status})
    session.expire_all()
    assert all(m.day == 2 for m in nights(lab, 1, start=2))
    assert "inner life" not in caplog.text


def test_a_goal_is_reached_missed_and_learned_from(lab):
    nights(lab, 1)
    first, second = lab.agents[:2]
    for agent, target in ((first, 5_000), (second, 90_000)):
        agent.mind = {**agent.mind, "goal": goal("reserve", start_value=1_000, target_value=target, value=1_000, due_day=2).model_dump(), "past_goals": []}
    after = nights(lab, 1, start=2)
    assert [(m.past_goals[-1].result, m.experience["reserve"] > 0) for m in after[:2]] == [("reached", True), ("missed", False)]
    assert all(m.goal and m.goal.started_day == 3 for m in after[:2])  # and life goes on
    assert "I reached my goal" in lab.memories(0, "success")[-1].content


def test_a_failure_costs_no_tick(lab, monkeypatch, caplog):
    nights(lab, 1)
    before = lab.agents[0].mind
    monkeypatch.setattr(memory, "live_through", lambda *_: 1 / 0)
    nights(lab, 1, start=2)
    assert lab.agents[0].mind == before
    assert "inner life" in caplog.text


def test_who_is_out_of_business_has_no_evening(lab):
    nights(lab, 1)
    lab.companies[0].status, lab.companies[0].closed_day = "bankrupt", 2
    after = nights(lab, 1, start=2)
    assert after[0].today == []
    assert all(o.with_company_id != lab.companies[0].id for m in after[1:] for o in m.today)


# From state to decisions


def test_a_ceo_without_a_state_decides_as_before():
    report = running_report(24, cash="20000.00")
    for name in NAMES:
        assert Strategist(brief(name, report)).style is style_of(PROFILES[name])


def test_stress_brings_out_different_things():
    def under_pressure(name):
        style = style_of(PROFILES[name])
        return style, adapt(style, character_of(PROFILES[name]), Mind(stress=90))

    normal, fighting = under_pressure("Victor")
    assert fighting.price < normal.price and fighting.reserve_days < normal.reserve_days
    normal, saving = under_pressure("Isabella")
    assert saving.reserve_days > normal.reserve_days and saving.marketing < normal.marketing
    normal, reaching = under_pressure("Ethan")
    assert reaching.partner > normal.partner
    normal, gambling = under_pressure("Charlotte")
    assert gambling.launch_gap < normal.launch_gap


def test_every_state_gives_valid_decisions():
    kinds = ("reserve", "debt_free", "known", "grow", "outdo", "craft", "ally", "expand", "pioneer", "takeover")
    for name in NAMES:
        for i, day in enumerate(range(20, 60)):
            mind = Mind(energy=(5, 50, 95)[i % 3], stress=(95, 40, 5)[i % 3], confidence=(5, 50, 95)[i % 3], needs=Needs(company=10, novelty=5),
                        goal=goal(kinds[i % 10], company_id=2), feelings=[toward(1, -80), toward(2, 80)])
            for report in (among_rivals(day, [shelf()], cash="30000.00"), running_report(day, cash="250.00", profit=-90)):
                decision = decide(name, report, mind)
                CeoDecision.model_validate(decision)
                assert all(parse_action(a)[0] for a in decision["actions"]), decision


def test_a_friend_is_spared_and_an_enemy_is_not():
    report = among_rivals(shelves=[shelf()])

    def price(name, feeling):
        return [a["price"] for a in decide(name, report, Mind(feelings=[toward(1, feeling)]))["actions"] if a["type"] == "set_price"]

    assert price("Oliver", 0) and not price("Oliver", 70)
    assert price("Marcus", -70) and not price("Marcus", 0)


def test_an_offer_is_judged_by_who_makes_it():
    report = running_report(21)
    report["proposals_received"] = [{"id": 4, "kind": "partnership", "from_company_id": 2, "from_company_name": "Rival", "amount": "0.00", "terms": {},
                                     "message": "", "day": 20, "trust": 45.0}]

    def accepts(feeling):
        return sum(a["accept"] for n in NAMES for a in decide(n, report, Mind(feelings=[toward(2, feeling)]))["actions"] if a["type"] == "respond_proposal")

    assert accepts(-60) == 0 < accepts(0) < accepts(60)


def test_a_goal_takes_several_days_and_steps():
    """Wanting to work with someone: first the talk, then the offer."""
    mind = Mind(goal=goal("ally", company_id=2))
    first = decide("Marcus", among_rivals(21), mind)["actions"]
    assert {"type": "visit_business", "company_id": 2, "purpose": "network"} in first
    assert not [a for a in first if a["type"] == "propose_partnership"]
    met = PastDecision(21, "networking", "", (PastAction("visit_business", {"company_id": 2, "purpose": "network"}, "executed", "a good talk"),))
    then = decide("Marcus", among_rivals(22), mind, decisions=(met,))
    assert [a["company_id"] for a in then["actions"] if a["type"] == "propose_partnership"] == [2]
    assert "closer to my goal" in then["reasoning_summary"]


def test_the_exhausted_do_less():
    report = among_rivals(shelves=[shelf()], cash="60000.00", profit=600)
    assert all(len(decide(name, report, Mind(energy=5))["actions"]) <= 4 for name in NAMES)


def test_surprises_come_now_and_then_and_from_some_more_than_others():
    def whims(name):
        seen = 0
        for seed in range(6):
            for day in range(30, 90):
                s = Strategist(brief(name, among_rivals(day, cash="30000.00", profit=300), seed=seed, mind=Mind(needs=Needs(novelty=30)).model_dump()))
                s.decide()
                seen += bool(s.whim)
        return seen / 360

    rate = {name: whims(name) for name in ("Charlotte", "Daniel", "Sophia", "Isabella")}
    assert 0.05 < rate["Charlotte"] < 0.35
    assert rate["Charlotte"] > rate["Daniel"] > max(rate["Sophia"], rate["Isabella"])


def test_twelve_ceos_in_the_same_situation_do_not_do_the_same():
    """Same report, same day, same state of mind: only who they are differs."""
    for day in (24, 31, 38):
        report = among_rivals(day, [shelf()], cash="25000.00", profit=250)
        decisions = [decide(name, report, Mind()) for name in NAMES]
        assert len({str(d["actions"]) for d in decisions}) >= 11
        assert len({tuple(sorted(a["type"] for a in d["actions"])) for d in decisions}) >= 7


def test_the_same_facts_lead_to_different_goals(lab):
    after = nights(lab, 1)
    options = Counter(m.goal.kind for m in after)
    assert len(options) >= 4 and max(options.values()) <= 5
    assert all(len(m.considered) == 3 and m.considered[0].score >= m.considered[1].score for m in after)


def test_a_running_world_wakes_up(lab, session):
    """A world from before migration 0007 has empty minds, and goes on without a reset."""
    session.execute(text("update agents set mind = '{}'::jsonb"))
    session.expire_all()
    assert session.scalar(select(Agent.mind).limit(1)) == {}
    lab.companies = list(session.scalars(select(Company).where(Company.world_id == lab.world.id).order_by(Company.id)))
    lab.agents = [lab.ctx(1).agents[c.id] for c in lab.companies]
    assert all(m.goal for m in nights(lab, 1, start=50))


def test_states_stay_within_bounds(lab):
    after = nights(lab, 25, profit=lambda i: (-900, 0, 900)[i % 3], cash=lambda i: (0, 500, 90_000)[i % 3])
    for m in after:
        Mind.model_validate(m.model_dump())
        assert len(m.history) == minds.HISTORY and len(m.past_goals) <= minds.PAST_GOALS and len(m.thoughts) <= 3
