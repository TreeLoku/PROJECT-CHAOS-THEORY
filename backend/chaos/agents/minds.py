"""The CEOs' inner life, without a language model: needs, mood, feelings about each other, a goal of several days, a private life.

Once a day, at hour 23, `live_through` turns what really happened into the state each CEO wakes up with. In the morning the
strategist reads that state and `adapt` lets it colour the way the CEO runs the business. So a bad week makes one CEO fight, another
save and a third call a friend, and what that brings changes the state again.

Everything is computed from database rows and seeded randomness keyed by CEO names: equal seeds live equal lives. Nothing here
moves money, and texts use the names of the CEOs only, never the names companies or products were given by their makers.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from random import Random
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..engine.context import Context
from ..models import Company, CompanyFinance, DecisionAction, Event, Proposal
from .brief import euros
from .characters import Character, character_of, chemistry
from .styles import Style, style_of

Mood = Literal["cheerful", "content", "calm", "focused", "confident", "restless", "lonely", "tired", "worried", "angry", "gloomy"]
GoalKind = Literal["reserve", "debt_free", "known", "grow", "outdo", "craft", "ally", "expand", "pioneer", "takeover"]
Need = Literal["security", "status", "company", "novelty", "craft"]
Label = Literal["friend", "friendly", "neutral", "rival", "enemy"]
Activity = Literal[
    "sleep_in", "papers", "run", "workout", "coffee", "early_start",
    "early_night", "hobby", "read", "walk", "dinner", "drinks", "show", "party", "work_late",
]

HISTORY, PAST_GOALS, CONSIDERED = 14, 5, 3
FRIEND, FRIENDLY, RIVAL, ENEMY = 45, 20, -20, -45
SCALE = {"ge": 0, "le": 100}


class Part(BaseModel):
    """Everything is always written, so the API can promise every field."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class Needs(Part):
    """0..100, where 100 is satisfied. `company` is the company of other people."""

    security: float = Field(60, **SCALE)  # type: ignore[call-overload]
    status: float = Field(50, **SCALE)  # type: ignore[call-overload]
    company: float = Field(60, **SCALE)  # type: ignore[call-overload]
    novelty: float = Field(60, **SCALE)  # type: ignore[call-overload]
    craft: float = Field(50, **SCALE)  # type: ignore[call-overload]


class Goal(Part):
    kind: GoalKind
    label: str
    why: str
    company_id: int | None = None
    started_day: int
    due_day: int
    start_value: float
    target_value: float
    value: float
    progress: float = Field(0, ge=0, le=1)


class Option(Part):
    """A goal that was weighed at the last choice."""

    kind: GoalKind
    label: str
    score: float


class PastGoal(Part):
    kind: GoalKind
    label: str
    result: Literal["reached", "missed", "dropped"]
    day: int


class Feeling(Part):
    company_id: int
    ceo: str
    feeling: float = Field(ge=-100, le=100)
    label: Label
    why: str
    day: int


class Outing(Part):
    """Private time, on the day after `Mind.day`."""

    start_hour: int
    end_hour: int
    activity: Activity
    place: str = Field(description="home:ceo:ID, property:ID, arcade:REGION_ID or park:REGION_ID")
    with_company_id: int | None = None
    reason: str


class PastDay(Part):
    day: int
    mood: Mood
    energy: float
    stress: float
    confidence: float


class Mind(Part):
    """The state a CEO wakes up with on `day` + 1. Computed by rules, not by a language model."""

    day: int = 0
    mood: Mood = "calm"
    energy: float = Field(75, **SCALE)  # type: ignore[call-overload]
    stress: float = Field(30, **SCALE)  # type: ignore[call-overload]
    confidence: float = Field(55, **SCALE)  # type: ignore[call-overload]
    needs: Needs = Field(default_factory=Needs)
    thoughts: list[str] = []
    goal: Goal | None = None
    considered: list[Option] = []
    past_goals: list[PastGoal] = []
    feelings: list[Feeling] = []
    today: list[Outing] = []
    history: list[PastDay] = []
    experience: dict[str, float] = Field(default={}, description="-1..1 per kind of goal: how it went before")

    def toward(self, company_id: int) -> float:
        return next((f.feeling for f in self.feelings if f.company_id == company_id), 0.0)


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return round(max(low, min(high, value)), 1)


def label_of(feeling: float) -> Label:
    if feeling >= FRIEND:
        return "friend"
    if feeling >= FRIENDLY:
        return "friendly"
    return "enemy" if feeling <= ENEMY else "rival" if feeling <= RIVAL else "neutral"


# --- what a state does to the business ----------------------------------------------------------------------------

# Factors on the habits in `Style`, or additions where a habit can be zero.
GOAL_HABITS: dict[str, dict[str, float]] = {
    "reserve": {"reserve_days": 1.35, "marketing": 0.75, "research": 0.75, "launch_gap": 1.4},
    "debt_free": {"debt": 0.0, "reserve_days": 1.1, "launch_gap": 1.2},
    "known": {"marketing": 1.5, "awareness_goal": 1.2},
    "grow": {"price": 0.98, "marketing": 1.25, "slack": 1.3, "launch_gap": 0.85},
    "outdo": {"marketing": 1.2, "research": 1.2, "launch_gap": 0.9},
    "craft": {"research": 1.7, "price": 1.02},
    "expand": {"reserve_days": 0.85, "regions": 1.3},
    "pioneer": {"launch_gap": 0.75, "research": 1.2},
}
GOAL_ADDS: dict[str, dict[str, float]] = {
    "outdo": {"scout": 0.3}, "ally": {"partner": 0.35}, "pioneer": {"novelty": 0.6}, "takeover": {"acquire": 0.4},
}
COPING_HABITS: dict[str, dict[str, float]] = {
    "fight": {"price": 0.97, "marketing": 1.25, "reserve_days": 0.8},
    "withdraw": {"reserve_days": 1.3, "marketing": 0.7, "research": 0.8, "launch_gap": 1.4},
    "reach_out": {"launch_gap": 1.2},
    "dig_in": {"slack": 0.5, "marketing": 0.85, "launch_gap": 1.2},
    "gamble": {"launch_gap": 0.6, "marketing": 1.3, "reserve_days": 0.8},
}
COPING_ADDS: dict[str, dict[str, float]] = {"fight": {"scout": 0.3}, "reach_out": {"partner": 0.3}, "gamble": {"debt": 0.2}}
UNIT_RANGE = ("marketing", "research", "debt", "dividend", "partner", "invest", "acquire", "scout")
WHOLE = {"launch_gap": 3, "regions": 1}


def adapt(style: Style, character: Character, mind: Mind) -> Style:
    """The CEO's habits, coloured by goal, stress and confidence."""
    values: dict[str, float] = {}

    def change(factors: Mapping[str, float], adds: Mapping[str, float]) -> None:
        for name, factor in factors.items():
            values[name] = values.get(name, getattr(style, name)) * factor
        for name, extra in adds.items():
            values[name] = values.get(name, getattr(style, name)) + extra

    if mind.goal:
        change(GOAL_HABITS.get(mind.goal.kind, {}), GOAL_ADDS.get(mind.goal.kind, {}))
    if mind.stress >= 65:
        change(COPING_HABITS[character.coping], COPING_ADDS.get(character.coping, {}))
    if mind.confidence >= 70:
        change({"reserve_days": 0.88, "launch_gap": 0.88}, {})
    elif mind.confidence <= 30:
        change({"reserve_days": 1.15, "launch_gap": 1.2}, {})
    for name, value in values.items():
        if name in UNIT_RANGE:
            values[name] = min(1.0, max(0.0, value))
        elif name in WHOLE:
            values[name] = max(WHOLE[name], round(value))
    if "awareness_goal" in values:
        values["awareness_goal"] = min(95.0, values["awareness_goal"])
    return replace(style, **values)  # type: ignore[arg-type]


# --- one night ------------------------------------------------------------------------------------------------------

# What an evening or a morning does: energy, stress, company, novelty.
EFFECTS: dict[str, tuple[float, float, float, float]] = {
    "sleep_in": (10, -3, 0, 0), "papers": (0, 0, 0, 2), "run": (2, -6, 0, 0), "workout": (2, -6, 0, 0), "coffee": (3, -2, 8, 1),
    "early_start": (-5, 2, 0, 0), "early_night": (14, -4, 0, 0), "hobby": (4, -8, 0, 6), "read": (6, -5, 0, 4), "walk": (4, -7, 0, 2),
    "dinner": (0, -7, 14, 3), "drinks": (-5, -8, 16, 5), "show": (-2, -7, 6, 12), "party": (-10, -9, 22, 12), "work_late": (-9, 4, 0, 0),
}
MORNINGS: dict[str, tuple[int, int, str]] = {
    "sleep_in": (6, 8, "home"), "papers": (6, 7, "home"), "run": (6, 7, "park"), "workout": (6, 7, "home"), "coffee": (7, 8, "arcade"),
    "early_start": (6, 8, "office"),
}
EVENINGS: dict[str, tuple[int, int, str]] = {
    "early_night": (20, 23, "home"), "hobby": (19, 22, "home"), "read": (20, 22, "home"), "walk": (19, 20, "park"), "dinner": (19, 21, "arcade"),
    "drinks": (20, 23, "arcade"), "show": (20, 22, "arcade"), "party": (20, 23, "home"), "work_late": (19, 22, "office"),
}
TOGETHER = ("dinner", "drinks", "show", "walk")
SETBACKS = ("distress", "contract_ended", "layoffs")
TRIUMPHS = ("milestone", "breakthrough", "recovery", "new_leader")


@dataclass(slots=True)
class Facts:
    """What the night needs to know about the day. Loaded once for the whole world."""

    finances: Mapping[int, Mapping[int, CompanyFinance]]  # by company and day
    actions: Mapping[int, list[DecisionAction]]  # today's, by company
    events: list[Event]
    proposals: list[Proposal]  # answered today
    scores: Mapping[int, list[float]]  # decisions measured today, by company


@dataclass(slots=True)
class _One:
    """One CEO during the night."""

    company: Company
    ceo: Any
    character: Character
    style: Style
    mind: Mind
    rng: Random
    news: list[str]  # reasons to feel something, for the thoughts
    swing: float = 0.0  # how today compared with an ordinary day


class _Night:
    def __init__(self, ctx: Context, facts: Facts):
        self.ctx, self.facts, self.day = ctx, facts, ctx.day
        self.everyone: dict[int, _One] = {}
        for company in sorted(ctx.live_companies, key=lambda c: ctx.ceos[c.ceo_id].name):
            ceo = ctx.ceos[company.ceo_id]
            self.everyone[company.id] = _One(
                company, ceo, character_of(ceo), style_of(ceo), Mind.model_validate(ctx.agents[company.id].mind or {}),
                ctx.rng("mind", ceo.name), [])
        self.value_order = sorted(self.everyone.values(), key=lambda o: (-o.company.valuation, o.ceo.name))

    def run(self) -> dict[int, Mind]:
        for one in self.everyone.values():
            one.mind.day = self.day
            self.know_everyone(one)
        self.dealings()
        for one in self.everyone.values():
            self.body_and_needs(one)
            self.review_goal(one)
        for one in self.everyone.values():
            one.mind.mood = self.mood(one)
            if one.mind.goal is None and one.company.established:
                self.choose_goal(one)
        self.plan_private_life()
        for one in self.everyone.values():
            m = one.mind
            m.thoughts = self.thoughts(one)
            m.history = [*m.history, PastDay(day=self.day, mood=m.mood, energy=m.energy, stress=m.stress, confidence=m.confidence)][-HISTORY:]
        return {company_id: one.mind for company_id, one in self.everyone.items()}

    # Feelings

    def know_everyone(self, one: _One) -> None:
        """Everybody has a first impression of everybody. Feelings drift slowly back to it."""
        known = {f.company_id: f for f in one.mind.feelings}
        feelings = []
        for other in self.everyone.values():
            if other is one:
                continue
            base = chemistry(one.ceo, other.ceo)
            f = known.get(other.company.id)
            if f:
                f.feeling = clamp(f.feeling + 0.03 * (base - f.feeling), -100, 100)
                f.label = label_of(f.feeling)
            else:
                why = "We think alike" if base > 8 else "We are nothing alike" if base < -8 else "We hardly know each other"
                f = Feeling(company_id=other.company.id, ceo=other.ceo.name, feeling=base, label=label_of(base), why=why, day=self.day)
            feelings.append(f)
        one.mind.feelings = feelings

    def feel(self, who: int | None, about: int | None, delta: float, why: str) -> None:
        one = self.everyone.get(who or 0)
        f = next((f for f in one.mind.feelings if f.company_id == about), None) if one else None
        if one is None or f is None:
            return
        if delta < 0:
            delta *= 0.6 + 0.8 * one.character.temper
        before = f.label
        f.feeling, f.why, f.day = clamp(f.feeling + delta, -100, 100), why, self.day
        f.label = label_of(f.feeling)
        if f.label != before and f.label in ("friend", "enemy"):
            one.news.append(f"{f.ceo} is {'a friend' if f.label == 'friend' else 'an enemy'} now.")

    def dealings(self) -> None:
        """What the CEOs did to each other today, in business and after hours."""
        for p in self.facts.proposals:
            a, b = p.from_company_id, p.to_company_id
            if a not in self.everyone or b not in self.everyone:
                continue
            receiver = self.everyone[b].ceo.name
            if p.status == "accepted":
                self.feel(a, b, 14, f"{receiver} said yes to my {p.kind} offer")
                self.feel(b, a, 12, f"We agreed on a {p.kind} deal")
                self.lift(a, 15)
                self.lift(b, 12)
            elif p.status == "rejected":
                self.feel(a, b, -7, f"{receiver} turned down my {p.kind} offer")
                self.lift(a, -5)
        for company_id, actions in self.facts.actions.items():
            for action in (x for x in actions if x.status == "executed"):
                self.deed(company_id, action)
        for one in self.everyone.values():
            for outing in one.mind.today:
                other = self.everyone.get(outing.with_company_id or 0)
                if other and one.ceo.name < other.ceo.name:  # once for the two of them
                    self.evening_together(one, other, outing)

    def deed(self, company_id: int, action: DecisionAction) -> None:
        actor = self.everyone.get(company_id)
        if actor is None:
            return
        # Actions are kept as they were written, so an id can be anything.
        name, (target, product_id) = actor.ceo.name, (
            x if isinstance(x, int) else 0 for x in map(action.parameters.get, ("company_id", "product_id")))
        if action.type == "propose_acquisition":
            self.feel(target, company_id, -12, f"{name} tried to buy my company")
        elif action.type == "visit_business" and action.parameters.get("purpose") == "network" and target in self.everyone:
            self.feel(company_id, target, 6, f"I had a good talk with {self.everyone[target].ceo.name}")
            self.feel(target, company_id, 6, f"{name} came by to talk")
            self.lift(company_id, 10)
            self.lift(target, 8)
        elif action.type == "set_price":
            product = self.ctx.products.get(product_id)
            if product is None or product.status != "active":
                return
            for one in self.everyone.values():
                hurt = one is not actor and any(
                    p.market_id == product.market_id and p.tier == product.tier and product.price < p.price for p in self.ctx.products_of(one.company.id))
                known = next((f for f in one.mind.feelings if f.company_id == company_id), None)
                if hurt and not (known and "undercut" in known.why and known.day > self.day - 4):  # one insult, not one a day
                    label = self.ctx.markets[product.market_id].key.replace("_", " ")
                    self.feel(one.company.id, company_id, -2 - 4 * one.ceo.competitiveness / 100, f"{name} undercut my {label} price")

    def evening_together(self, one: _One, other: _One, outing: Outing) -> None:
        """Usually pleasant. Two people who do not get on can also end up arguing."""
        tension = -min(chemistry(one.ceo, other.ceo), one.mind.toward(other.company.id), other.mind.toward(one.company.id)) / 100
        argued = self.ctx.rng("evening", one.ceo.name, other.ceo.name).random() < 0.05 + max(0.0, tension) + 0.08 * (one.character.temper + other.character.temper) / 2
        what = {"dinner": "over dinner", "drinks": "over drinks", "show": "after the show", "walk": "on our walk"}.get(outing.activity, "last night")
        for me, you in ((one, other), (other, one)):
            if argued:
                self.feel(me.company.id, you.company.id, -10, f"We argued {what}")
                me.mind.stress = clamp(me.mind.stress + 8)
            else:
                self.feel(me.company.id, you.company.id, 7, f"We had a good time {what}")
                self.lift(me.company.id, 8)

    def lift(self, company_id: int, delta: float) -> None:
        if one := self.everyone.get(company_id):
            one.mind.needs.company = clamp(one.mind.needs.company + delta)

    # Body and needs

    def body_and_needs(self, one: _One) -> None:
        m, c, ch = one.mind, one.company, one.character
        done = [a for a in self.facts.actions.get(c.id, []) if a.status == "executed"]
        own = [e for e in self.facts.events if c.id in (e.company_id, e.other_company_id)]
        finance = self.facts.finances.get(c.id, {}).get(self.day)
        cash = float(finance.cash) if finance else float(self.ctx.cash(c))
        week = [f for d, f in self.facts.finances.get(c.id, {}).items() if d > self.day - 7]
        costs = max(sum(float(f.wages + f.rent + f.interest) for f in week) / len(week), 25.0) if week else 25.0

        spent = 2.0 * len(done) + 3 * sum(a.type in ("visit_business", "negotiate_supplier") or a.type.startswith("propose") for a in done)
        free = [EFFECTS[o.activity] for o in m.today] or [(5, -4, 4, 2)]
        energy, stress, company, novelty = (sum(e[i] for e in free) for i in range(4))
        m.energy = clamp(m.energy + 8 - spent - 0.09 * m.stress + energy + 0.08 * (60 - m.energy))

        n = m.needs
        owed = float(finance.loans) if finance else 0.0
        days_covered = (cash - 0.6 * owed) / (one.style.reserve_days * costs)
        secure = 0.0 if c.days_in_arrears else clamp(20 + 30 * days_covered)
        if week and sum(float(f.net_profit) for f in week) < 0:
            secure *= 0.75
        n.security = clamp(n.security + 0.35 * (secure - n.security))
        rank = self.value_order.index(one)
        n.status = clamp(n.status + 0.3 * (100 * (1 - rank / max(len(self.value_order) - 1, 1)) - n.status)
                         + 12 * sum(e.kind in TRIUMPHS and e.company_id == c.id for e in own))
        n.company = clamp(n.company - 5 - 11 * ch.sociable + company)
        fresh = {"create_product": 25, "open_market": 45, "expand_region": 20, "launch_marketing": 2, "visit_business": 3, "establish_company": 40}
        n.novelty = clamp(n.novelty - 4 - 8 * one.ceo.innovation / 100 + novelty + sum(fresh.get(a.type, 0) for a in done))
        products = self.ctx.products_of(c.id)
        best = max((p.quality for p in products), default=20.0)
        n.craft = clamp(n.craft + 0.2 * (best + 6 * any(a.type == "invest_research" for a in done) - n.craft))

        setbacks = sum(e.kind in SETBACKS and e.company_id == c.id for e in own) + sum(a.status == "failed" for a in self.facts.actions.get(c.id, [])) / 3
        pressure = 10 + 1.5 * len(done) + 0.55 * (100 - n.security) + 0.25 * (100 - m.energy) + 0.1 * (100 - n.company) + 12 * min(setbacks, 3) * (0.5 + ch.temper)
        lost, worth = -sum(float(f.net_profit) for f in week), float(finance.equity) if finance else 10_000.0
        pressure += min(40.0, 120 * max(lost, 0.0) / max(worth, 1000.0)) + 0.12 * (100 - n.status) * ch.needs.get("status", 1.0)
        m.stress = clamp(m.stress + 0.4 * (pressure - m.stress) + 0.6 * stress)
        if scores := self.facts.scores.get(c.id):
            m.confidence = clamp(m.confidence + 9 * sum(scores) / len(scores))
        profit = float(finance.net_profit) if finance else 0.0
        usual = -lost / max(len(week), 1)
        surprise = max(-10.0, min(10.0, 8 * (profit - usual) / max(abs(usual), 50.0)))
        warmth = sum(5 if f.why.startswith("We had") else -8 for f in m.feelings if f.day == self.day and f.why.startswith(("We had", "We argued")))
        one.swing = surprise + warmth - 8 * min(setbacks, 2) + 8 * any(e.kind in TRIUMPHS and e.company_id == c.id for e in own) + one.rng.gauss(0, 5)
        m.confidence = clamp(m.confidence + 0.08 * (30 + 0.4 * n.status - m.confidence) + (1.5 if profit > 0 else -1.5 if profit < 0 else 0))

    def happiness(self, one: _One) -> float:
        needs = one.mind.needs.model_dump()
        weights = {name: one.character.needs.get(name, 1.0) for name in needs}
        return sum(needs[n] * w for n, w in weights.items()) / sum(weights.values())

    def mood(self, one: _One) -> Mood:
        m, happy = one.mind, self.happiness(one) + one.swing
        fresh_anger = any(f.day == self.day and f.feeling <= RIVAL and not f.why.startswith("We ") for f in m.feelings)
        if m.energy < 22:
            return "tired"
        if m.stress >= 55:
            if one.swing >= 6:
                return "focused"  # one good day in hard times
            return "angry" if fresh_anger or (one.character.temper >= 0.55 and one.swing <= 2) else "worried"
        if fresh_anger and one.character.temper >= 0.55:
            return "angry"
        if m.needs.company < 25 and one.character.needs.get("company", 1.0) >= 0.8:
            return "lonely"
        if m.needs.novelty < 22 and one.swing < 4 and one.character.needs.get("novelty", 1.0) >= 0.8:
            return "restless"
        if happy < 42 or (m.confidence <= 20 and one.swing < 0):
            return "gloomy" if m.stress < 40 else "worried"
        if m.confidence >= 75 and one.swing >= 0:
            return "confident"
        if happy >= 70:
            return "cheerful"
        if m.goal and 0.3 <= m.goal.progress:
            return "focused"
        return "content" if happy >= 54 else "calm"

    # Goals

    def value(self, one: _One, kind: str, company_id: int | None = None) -> float:
        """How far this company is on the scale of that goal."""
        c, ctx = one.company, self.ctx
        history = self.facts.finances.get(c.id, {})
        if kind == "reserve":
            return float(history[self.day].cash) if self.day in history else 0.0
        if kind == "debt_free":
            return float(history[self.day].loans) if self.day in history else 0.0
        if kind == "known":
            return c.awareness
        if kind == "grow":
            week = [float(f.revenue) for d, f in history.items() if d > self.day - 7]
            return sum(week) / len(week) if week else 0.0
        if kind == "craft":
            return max((p.quality for p in ctx.products_of(c.id)), default=0.0)
        if kind == "expand":
            return float(len(ctx.company_regions[c.id]))
        if kind == "pioneer":
            return float(len({p.market_id for p in ctx.products_of(c.id)}))
        other = ctx.companies.get(company_id or 0)
        if other is None:
            return 0.0
        if kind == "ally":
            return float(any({p.company_a_id, p.company_b_id} == {c.id, other.id} for p in ctx.partnerships))
        if kind == "takeover":
            return float(other.acquired_by_company_id == c.id)
        return 100 * float(c.valuation) / max(float(other.valuation), 1.0)  # outdo

    def review_goal(self, one: _One) -> None:
        m, g = one.mind, one.mind.goal
        if g is None:
            return
        g.value = round(self.value(one, g.kind, g.company_id), 2)
        span = g.target_value - g.start_value
        g.progress = round(max(0.0, min(1.0, (g.value - g.start_value) / span)), 3) if span else 1.0
        gone = g.company_id is not None and g.company_id not in self.everyone
        result: Literal["reached", "missed", "dropped"] | None = None
        if g.progress >= 1:
            result = "reached"
        elif gone or (one.company.status == "distressed" and g.kind not in ("reserve", "debt_free")):
            result = "dropped"
        elif self.day >= g.due_day:
            result = "missed"
        if result is None:
            return
        old = m.experience.get(g.kind, 0.0)
        lesson = {"reached": 1.0, "missed": -0.6 + g.progress, "dropped": old}[result]
        m.experience[g.kind] = round(old + 0.35 * (lesson - old), 3)
        m.confidence = clamp(m.confidence + {"reached": 14, "missed": -9, "dropped": -4}[result])
        if result == "reached":
            m.stress = clamp(m.stress - 10)
        one.news.append({"reached": "I did it: {}.", "missed": "I ran out of time: {}.", "dropped": "I let it go: {}."}[result].format(_lower(g.label)))
        m.past_goals = [*m.past_goals, PastGoal(kind=g.kind, label=g.label, result=result, day=self.day)][-PAST_GOALS:]
        m.goal = None

    def candidates(self, one: _One) -> Iterable[tuple[GoalKind, str, str, int | None, float, float, int, float]]:
        """kind, label, why, company, now, target, days, how much it is needed (0..1)."""
        c, n, ctx = one.company, one.mind.needs, self.ctx
        lack = {k: (100 - v) / 100 for k, v in n.model_dump().items()}
        cash = self.value(one, "reserve")
        target = max(1.4 * cash, 3000.0)
        yield "reserve", f"Put {euros(target)} in the bank", "I sleep better with money in the bank", None, cash, target, 21, lack["security"]
        if (debt := self.value(one, "debt_free")) > 0:
            yield "debt_free", "Owe the bank nothing", "I do not like owing anyone", None, debt, 0.0, 24, lack["security"]
        if c.awareness < 75:
            target = min(90.0, c.awareness + 15)
            yield "known", f"Be known by {target:.0f} in 100 people", "Nobody can love what they have never heard of", None, c.awareness, target, 14, lack["status"]
        sales = self.value(one, "grow")
        if sales > 0:
            yield "grow", f"Sell for {euros(1.3 * sales)} a day", "Standing still is going backwards", None, sales, 1.3 * sales, 18, lack["status"]
        ahead = [o for o in self.value_order[: self.value_order.index(one)] if o.company.valuation < 3 * c.valuation]
        if ahead:
            # Someone disliked is the better reason; otherwise the next one up.
            rival = min(ahead, key=lambda o: (one.mind.toward(o.company.id) - 8 * self.value_order.index(o), o.ceo.name))
            grudge = max(0.0, -one.mind.toward(rival.company.id)) / 100
            yield "outdo", f"Be worth more than {rival.ceo.name}'s company", f"I cannot stand looking up at {rival.ceo.name}", rival.company.id, \
                self.value(one, "outdo", rival.company.id), 100.0, 25, min(1.0, 0.8 * lack["status"] + grudge)
        quality = self.value(one, "craft")
        if 0 < quality < 85:
            yield "craft", f"Make something of quality {quality + 8:.0f}", "I want to be proud of what we sell", None, quality, quality + 8, 20, lack["craft"]
        allies = {x for p in ctx.partnerships for x in (p.company_a_id, p.company_b_id) if c.id in (p.company_a_id, p.company_b_id)}
        warm = [f for f in one.mind.feelings if f.company_id not in allies and f.feeling > 0 and self.everyone[f.company_id].company.established]
        if warm:
            friend = max(warm, key=lambda f: (f.feeling, f.ceo))
            yield "ally", f"Work together with {friend.ceo}", f"I get on with {friend.ceo}, and nobody makes it alone", friend.company_id, 0.0, 1.0, 16, lack["company"]
        here = len(ctx.company_regions[c.id])
        if here < len(ctx.regions):
            yield "expand", "Open a shop in another region", "There is more to this country than one town", None, here, here + 1.0, 18, (lack["novelty"] + lack["status"]) / 2
        markets = self.value(one, "pioneer")
        yield "pioneer", "Sell something we have never sold before", "I am getting bored with what we do", None, markets, markets + 1, 20, lack["novelty"]
        prey = [o for o in self.value_order if o is not one and o.company.established and o.company.valuation * 2 < c.valuation]
        if prey and self.day > 25:
            weak = min(prey, key=lambda o: (one.mind.toward(o.company.id), o.ceo.name))
            yield "takeover", f"Buy {weak.ceo.name}'s company", f"{weak.ceo.name}'s company would do better as part of mine", weak.company.id, 0.0, 1.0, 25, lack["status"]

    def choose_goal(self, one: _One) -> None:
        """Weighs every goal: what I like, what I miss, what worked before, and a little of today's whim."""
        m = one.mind
        last = {p.kind for p in m.past_goals[-1:]}
        weighed = []
        for kind, label, why, company_id, now, target, days, need in self.candidates(one):
            weight = one.character.needs.get({"reserve": "security", "debt_free": "security", "craft": "craft", "ally": "company",
                                              "expand": "novelty", "pioneer": "novelty"}.get(kind, "status"), 1.0)
            score = one.character.goals.get(kind, 0.3) + 0.5 * need * weight + 0.4 * m.experience.get(kind, 0.0) - 0.35 * (kind in last)
            if one.company.status == "distressed" or m.stress > 75:
                score += 0.6 if kind in ("reserve", "debt_free") else -0.2
            score += one.rng.gauss(0, 0.08 + 0.12 * one.character.impulse)
            weighed.append((round(score, 3), kind, label, why, company_id, now, target, days))
        weighed.sort(key=lambda w: (-w[0], w[1]))
        m.considered = [Option(kind=w[1], label=w[2], score=w[0]) for w in weighed[:CONSIDERED]]
        _, kind, label, why, company_id, now, target, days = weighed[0]
        days = round(days * one.rng.uniform(0.8, 1.2))
        m.goal = Goal(kind=kind, label=label, why=why, company_id=company_id, started_day=self.day + 1, due_day=self.day + days,
                      start_value=round(now, 2), target_value=round(target, 2), value=round(now, 2))

    # Private life

    def plan_private_life(self) -> None:
        for one in self.everyone.values():
            one.mind.today = []
        busy: set[int] = set()
        # The loneliest person picks up the phone first.
        for one in sorted(self.everyone.values(), key=lambda o: (o.mind.needs.company - 40 * o.character.sociable, o.ceo.name)):
            if one.company.id in busy or not one.company.home_region_id:
                continue
            wish = 0.15 + 0.45 * one.character.sociable + (60 - one.mind.needs.company) / 100
            if one.mind.energy < 25 or one.rng.random() > wish:
                continue
            host = self.accepts(one, busy)
            if host:
                activity = next((a for a in one.character.loves if a in TOGETHER), "dinner")
                busy |= {one.company.id, host.company.id}
                place = self.place(one, EVENINGS[activity][2])
                self.spend(one, activity, place, host, f"I asked {host.ceo.name} to come along")
                self.spend(host, activity, place, one, f"{one.ceo.name} asked me along")
        for one in self.everyone.values():
            self.pick(one, MORNINGS)
            if one.company.id not in busy:
                self.pick(one, EVENINGS)
            one.mind.today.sort(key=lambda o: o.start_hour)

    def accepts(self, one: _One, busy: set[int]) -> _One | None:
        """The first of the three people I like best who has time and feels like it."""
        liked = sorted((f for f in one.mind.feelings if f.feeling > 0 and f.company_id not in busy), key=lambda f: (-f.feeling - one.rng.uniform(0, 25), f.ceo))
        for f in liked[:3]:
            other = self.everyone[f.company_id]
            if not other.company.home_region_id or other.mind.energy < 25:
                continue
            if one.rng.random() < 0.35 + other.mind.toward(one.company.id) / 100 + 0.3 * other.character.sociable:
                return other
        return None

    def pick(self, one: _One, options: Mapping[str, tuple[int, int, str]]) -> None:
        m, ch = one.mind, one.character
        office = self.place(one, "office")
        scores = {}
        for name, (_, _, where) in options.items():
            if where == "office" and office is None:
                continue
            energy, stress, company, novelty = EFFECTS[name]
            score = 0.6 * (name in ch.loves) + 0.2 * (name in ch.loves[:2]) + one.rng.uniform(0, 0.5)
            score += energy * (60 - m.energy) / 700 - stress * m.stress / 900 + company * (55 - m.needs.company) / 900 + novelty * (55 - m.needs.novelty) / 900
            if name in ("work_late", "early_start") and m.stress >= 55:
                score += {"dig_in": 0.7, "fight": 0.5}.get(ch.coping, -0.3)
            if name == "party" and m.stress >= 55 and ch.coping != "gamble":
                score -= 0.5
            scores[name] = score
        name = max(sorted(scores), key=lambda k: scores[k])
        reason = {
            "sleep_in": "I need the sleep", "papers": "I want to know what is going on", "run": "Running clears my head", "workout": "I want to feel strong today",
            "coffee": "A coffee among people before work", "early_start": "There is too much to do", "early_night": "I am worn out",
            "hobby": f"An evening for myself: {ch.hobby}", "read": "A good book and nobody around", "walk": "I need some air", "dinner": "I do not feel like cooking",
            "drinks": "I want to be among people", "show": "I want to see something new", "party": "My door is open tonight", "work_late": "The work is not finished",
        }[name]
        self.spend(one, name, self.place(one, options[name][2]), None, reason)

    def spend(self, one: _One, activity: str, place: str | None, other: _One | None, reason: str) -> None:
        start, end, _ = MORNINGS.get(activity) or EVENINGS[activity]
        one.mind.today.append(Outing(
            start_hour=start, end_hour=end, activity=activity, place=place or f"home:ceo:{one.ceo.id}",  # type: ignore[arg-type]
            with_company_id=other.company.id if other else None, reason=reason))

    def place(self, one: _One, where: str) -> str | None:
        region = one.company.home_region_id
        if where in ("park", "arcade") and region:
            return f"{where}:{region}"
        if where == "office":
            sites = [p for p in self.ctx.leases[one.company.id] if p.kind != "outlet" and p.region_id == region]
            return f"property:{min(sites, key=lambda p: (p.leased_day or 0, p.id)).id}" if sites else None
        return f"home:ceo:{one.ceo.id}"

    # Thoughts

    def thoughts(self, one: _One) -> list[str]:
        m, found = one.mind, list(one.news[:2])
        found.append(one.rng.choice(MOOD_THOUGHTS[m.mood]))
        strong = [f for f in m.feelings if f.day == self.day and (abs(f.feeling) >= 15 or f.why.startswith("We argued"))]
        if strong:
            f = max(strong, key=lambda f: (abs(f.feeling), f.ceo))
            found.append(f"{f.why}. " + {"friend": "I am glad we know each other.", "friendly": "I like that.", "neutral": "We will see.",
                                         "rival": "I will remember that.", "enemy": "That will cost them."}[f.label])
        if m.goal:
            left = m.goal.due_day - self.day
            found.append(f"{m.goal.why}." if m.goal.started_day > self.day else
                         f"{m.goal.label}: {'almost there' if m.goal.progress >= 0.75 else 'getting there' if m.goal.progress >= 0.3 else 'still a long way to go'}, {left} days left.")
        return found[:3]


MOOD_THOUGHTS: dict[str, tuple[str, ...]] = {
    "cheerful": ("Life is good.", "I woke up humming.", "I would not trade places with anyone."),
    "content": ("Things are going the way they should.", "A good day, all in all.", "I can live with this."),
    "calm": ("One thing at a time.", "Nothing to worry about, nothing to celebrate.", "Let us see what tomorrow brings."),
    "focused": ("I know exactly what I am doing.", "Not now, I am busy.", "We are on the right track."),
    "confident": ("Nobody can stop me now.", "Everything I touch works.", "Time to think bigger."),
    "restless": ("I need something new.", "The same again tomorrow? No.", "I am bored."),
    "lonely": ("When did I last talk about something other than work?", "It is quiet at home.", "I should call someone."),
    "tired": ("I can hardly keep my eyes open.", "I need a day off.", "Everything is heavy today."),
    "worried": ("I keep doing the sums, and they keep coming out wrong.", "What if this does not work?", "I did not sleep well."),
    "angry": ("I have had enough of this.", "Somebody is going to notice me tomorrow.", "This is not over."),
    "gloomy": ("What am I doing this for?", "It used to be more fun.", "I do not feel like anything."),
}


def _lower(text: str) -> str:
    return text[:1].lower() + text[1:]


def live_through(ctx: Context, facts: Facts) -> dict[int, Mind]:
    """The state of every living CEO after today, by company id."""
    return _Night(ctx, facts).run()
