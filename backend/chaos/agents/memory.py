"""What CEOs remember and what they learn from it.

Memories are written only here, from database rows: decisions and what became of them, events, resolved proposals
and daily finances. An agent cannot write to its memory, except that its own decision text is quoted in it.

Every day (hour 23, inside the tick transaction) `record_day`
  1. writes short-term memories of the day and long-term memories of milestones and deals,
  2. measures decisions made SCORE_WINDOW days ago against the company's own profit,
  3. nudges `agents.learned` towards what preceded good results and away from what preceded bad ones,
  4. turns repeated results into lessons, and condenses what is old into digests.
"""

import logging
import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..engine.context import LIVE, Context
from ..models import (
    Agent,
    AgentDecision,
    AgentMemory,
    Company,
    CompanyFinance,
    DecisionAction,
    Event,
    Proposal,
    utcnow,
)
from ..sanitize import clean_text
from ..world.genesis import initial_tendencies
from .brief import TENDENCIES, Memory, PastAction, PastDecision, euros
from .minds import Facts, Mind, live_through
from .schemas import action_adapter

log = logging.getLogger(__name__)

SCORE_WINDOW = 5  # days after a decision before it is judged
SHORT_DAYS = 10  # short-term memories older than this are condensed
CONDENSE_EVERY = 5
LONG_CAP, LONG_KEEP = 60, 50
HIGHLIGHT_GAP = 5  # days between two "success" or two "failure" memories drawn from scores
LESSON_WINDOW, LESSON_USES, LESSON_MEAN = 60, 5, 0.25
MAX_CONTENT = 320
MAX_RIVAL_NEWS = 5

LEARNING_STEP = 0.02
REVERSION = 0.03  # pull back towards the starting personality, per measured decision
BAND = 0.25  # a tendency never strays further than this from where the CEO started
MARKET_RATE = 0.15
MARKET_FADE = 0.99

MONEY_FIELDS = ("price", "target_price", "amount", "daily_salary")
ACTION_TYPES = frozenset(action_adapter.json_schema()["discriminator"]["mapping"])
ACTION_EFFECTS = {
    "launch_marketing": ("marketing_intensity", 1), "invest_research": ("quality_focus", 1),
    "hire": ("expansion_appetite", 1), "lease_property": ("expansion_appetite", 1),
    "expand_region": ("expansion_appetite", 1), "open_market": ("expansion_appetite", 1),
    "dismiss": ("expansion_appetite", -1), "end_lease": ("expansion_appetite", -1),
    "take_loan": ("debt_appetite", 1), "repay_loan": ("debt_appetite", -1),
    "propose_partnership": ("deal_appetite", 1), "propose_investment": ("deal_appetite", 1),
    "propose_acquisition": ("deal_appetite", 1),
}
WITHOUT_RESULT = ("visit_business",)  # by itself this moves no money, so profit says nothing about it
BAD_WORDS = ("bankrupt", "default", "arrears", "insolv", "distress", "missed", "loss", "seiz", "rejected", "failed")
GOOD_WORDS = ("milestone", "profit", "record", "launch", "expan", "acqui", "open", "founded", "established", "repaid", "leader")


# --- scoring and learning: pure functions ---------------------------------------------------------------------


def score_outcome(before: list[float], after: list[float], equity: float) -> float:
    """-1..1. `after` starts on the day of the decision. A €10,000 company making €100 a day more scores about 0.7.

    One-off costs on the day itself count towards the level but not the trend, so investing is not punished twice.
    """
    scale = max(100.0, 0.01 * abs(equity))
    later = after[1:] or after
    base = sum(before) / len(before) if before else 0.0
    level = max(-1.5, min(1.5, sum(after) / len(after) / scale))
    trend = max(-2.0, min(2.0, (sum(later) / len(later) - base) / scale))
    return round(math.tanh(0.35 * level + 0.65 * trend), 3)


def learn(
    learned: Mapping[str, Any], anchor: Mapping[str, float], exposure: Mapping[str, float], score: float,
    markets: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """The next `agents.learned`.

    `exposure`: how far (-1..1) the decision leaned into each tendency. `markets`: today's result (-1..1) in each
    market the company sells in.
    """
    result = dict(learned)
    for name in TENDENCIES:
        start = float(anchor[name])
        value = float(learned.get(name, start))
        value += LEARNING_STEP * score * max(-1.0, min(1.0, exposure.get(name, 0.0))) + REVERSION * (start - value)
        result[name] = round(max(0.0, start - BAND, min(1.0, start + BAND, value)), 4)
    experience = {}
    known = learned.get("markets", {})
    for key in sorted({*known, *(markets or {})}):
        value = float(known.get(key, 0.0))
        if markets and key in markets:
            value += MARKET_RATE * (max(-1.0, min(1.0, markets[key])) - value)
        else:
            value *= MARKET_FADE  # old verdicts fade, so a market can get a second chance
        value = round(max(-1.0, min(1.0, value)), 4)
        if abs(value) >= 0.01:
            experience[key] = value
    result["markets"] = experience
    return result


# --- writing --------------------------------------------------------------------------------------------------


def _quote(value: object, length: int = 60) -> str:
    """Another agent's words, marked as data."""
    return '"' + clean_text(str(value), length).replace('"', "'") + '"'


def _own(value: object, length: int) -> str:
    return clean_text(str(value), length)


class _Recorder:
    """One day's work for the whole world. All reads are world-wide queries, never one per CEO."""

    def __init__(self, ctx: Context):
        self.ctx, self.session, self.day = ctx, ctx.session, ctx.day
        s, wid, day = ctx.session, ctx.world.id, ctx.day
        agent_ids = [a.id for a in ctx.agents.values()]
        self.memories: dict[int, list[AgentMemory]] = defaultdict(list)
        for m in s.scalars(select(AgentMemory).where(AgentMemory.agent_id.in_(agent_ids)).order_by(AgentMemory.id)):
            self.memories[m.agent_id].append(m)
        self.finances: dict[int, dict[int, CompanyFinance]] = defaultdict(dict)
        first = day - max(2 * SCORE_WINDOW + CONDENSE_EVERY, SHORT_DAYS + 2 * CONDENSE_EVERY)
        for f in s.scalars(
            select(CompanyFinance).where(CompanyFinance.world_id == wid, CompanyFinance.day.between(first, day))
        ):
            self.finances[f.company_id][f.day] = f
        self.decisions: dict[int, list[AgentDecision]] = defaultdict(list)
        rows = list(
            s.scalars(
                select(AgentDecision)
                .where(
                    AgentDecision.world_id == wid, AgentDecision.day <= day,
                    or_(AgentDecision.day == day, AgentDecision.outcome_score.is_(None)),
                    AgentDecision.day >= day - SCORE_WINDOW - CONDENSE_EVERY,
                )
                .order_by(AgentDecision.id)
            )
        )
        for d in rows:
            self.decisions[d.company_id].append(d)
        self.actions: dict[int, list[DecisionAction]] = defaultdict(list)
        if rows:
            for a in s.scalars(
                select(DecisionAction)
                .where(DecisionAction.decision_id.in_([d.id for d in rows]))
                .order_by(DecisionAction.decision_id, DecisionAction.position)
            ):
                self.actions[a.decision_id].append(a)
        self.events = list(
            s.scalars(select(Event).where(Event.world_id == wid, Event.tick.between((day - 1) * 24, day * 24 - 1), Event.company_id.is_not(None)).order_by(Event.id))
        )
        self.proposals = list(
            s.scalars(select(Proposal).where(Proposal.world_id == wid, Proposal.resolved_day == day).order_by(Proposal.id))
        )
        self.scores: dict[int, list[float]] = {}  # of the decisions measured today
        self.sells_in: dict[int, set[str]] = defaultdict(set)
        for p in ctx.products.values():
            if p.status == "active":
                self.sells_in[p.company_id].add(ctx.markets[p.market_id].key)

    def add(
        self, agent: Agent, scope: str, kind: str, content: str, importance: float, tags: Iterable[str] = (), *,
        event_id: int | None = None, decision_id: int | None = None,
    ) -> AgentMemory:
        row = AgentMemory(
            agent_id=agent.id, scope=scope, kind=kind, content=clean_text(content, MAX_CONTENT),
            tags=sorted(set(tags)), importance=importance, day=self.day, event_id=event_id, decision_id=decision_id,
        )
        self.session.add(row)
        self.memories[agent.id].append(row)
        return row

    def forget(self, agent: Agent, rows: Iterable[AgentMemory]) -> None:
        gone = {id(m) for m in rows}
        for m in self.memories[agent.id]:
            if id(m) in gone:
                if m in self.session.new:
                    self.session.expunge(m)
                else:
                    self.session.delete(m)
        self.memories[agent.id] = [m for m in self.memories[agent.id] if id(m) not in gone]

    # Describing actions

    def _market_of(self, action: DecisionAction) -> str | None:
        p = action.parameters
        if action.type in ("create_product", "establish_company"):
            key = p.get("market") or p.get("focus_market")
            return key if isinstance(key, str) and key in self.ctx.market_by_key else None
        product_id = p.get("product_id")
        product = self.ctx.products.get(product_id) if isinstance(product_id, int) else None
        return self.ctx.markets[product.market_id].key if product else None

    def _tags(self, action: DecisionAction) -> list[str]:
        tags = [f"action:{action.type}"] if action.type in ACTION_TYPES else []
        if market := self._market_of(action):
            tags.append(f"market:{market}")
        other = action.parameters.get("company_id")
        if isinstance(other, int) and other in self.ctx.companies:
            tags.append(f"company:{other}")
        region = action.parameters.get("region")
        if isinstance(region, str) and region in self.ctx.region_by_key:
            tags.append(f"region:{region}")
        return tags

    def _company(self, parameters: dict) -> Company | None:
        """The company an action names. Refused actions are kept as the model wrote them, so this can be anything."""
        company_id = parameters.get("company_id")
        return self.ctx.companies.get(company_id) if isinstance(company_id, int) else None

    def _describe(self, action: DecisionAction) -> str:
        p = action.parameters
        label = _own(action.type, 30).replace("_", " ")
        product_id = p.get("product_id")
        product = self.ctx.products.get(product_id) if isinstance(product_id, int) else None
        host = self._company(p)
        if action.type == "visit_business" and host:
            label, product = f"visit {_quote(host.name)} to {_own(p.get('purpose', ''), 10)}", None
        subject = product.name if product else p.get("name") or p.get("region") or p.get("kind") or p.get("role") or p.get("resource")
        parts = [label]
        if subject:
            parts.append(_own(subject, 40))
        for field in ("price", "target_price", "amount", "units_per_day", "count", "daily_salary", "percent", "quantity"):
            if field in p:
                sign = "€" if field in MONEY_FIELDS else ""
                parts.append(f"{field.replace('_', ' ')} {sign}{_own(p[field], 14)}")
        return " ".join(parts)

    def _exposure(self, actions: Iterable[DecisionAction]) -> dict[str, float]:
        """How far the executed actions leaned into each tendency, averaged per tendency."""
        votes: dict[str, list[float]] = defaultdict(list)
        for a in actions:
            if a.status != "executed":
                continue
            if effect := ACTION_EFFECTS.get(a.type):
                votes[effect[0]].append(effect[1])
            if a.type == "respond_proposal":
                votes["deal_appetite"].append(1 if a.parameters.get("accept") is True else -1)
            if a.type == "create_product":
                votes["quality_focus"].append({"premium": 1, "economy": -1}.get(a.parameters.get("tier", ""), 0))
            price = a.parameters.get("price" if a.type == "set_price" else "target_price")
            market = self._market_of(a)
            if price is not None and market and a.type in ("set_price", "create_product"):
                usual = float(self.ctx.market_by_key[market].reference_price) * self.ctx.world.price_level
                votes["price_aggression"].append(max(-1.0, min(1.0, 5 * (1 - float(price) / usual))))
        return {name: sum(v) / len(v) for name, v in votes.items()}

    # The steps

    def today(self, company: Company, agent: Agent) -> None:
        for d in self.decisions[company.id]:
            if d.day != self.day:
                continue
            actions = self.actions[d.id]
            done = [a for a in actions if a.status == "executed"]
            refused = [a for a in actions if a.status in ("rejected", "failed")]
            tags = [t for a in done for t in self._tags(a)]
            what = "; ".join(self._describe(a) for a in done) or "no changes made"
            self.add(agent, "short", "decision", f"I did: {what}. Why: {_own(d.reasoning_summary, 140)}", 0.45, tags, decision_id=d.id)
            if refused:
                text = "; ".join(f"{self._describe(a)} ({_own(a.detail, 80) or a.status})" for a in refused[:3])
                self.add(agent, "short", "problem", f"Did not go through: {text}", 0.55,
                         [t for a in refused for t in self._tags(a)], decision_id=d.id)
            for a in done:
                if a.type == "set_strategy":
                    self.add(agent, "long", "strategy", f"I set a new strategy: {_own(a.parameters.get('strategy', ''), 240)}",
                             0.7, self._tags(a), decision_id=d.id)
                elif a.type == "establish_company":
                    self.add(agent, "long", "strategy",
                             f"I founded {_own(company.name, 60)} with a focus on {_own(a.parameters.get('focus_market', ''), 40)}",
                             0.8, self._tags(a), decision_id=d.id)
        f = self.finances[company.id].get(self.day)
        if company.days_in_arrears > 0:
            cash = f" with {euros(f.cash)} in the bank" if f else ""
            self.add(agent, "short", "problem", f"Obligations unpaid for {company.days_in_arrears} days{cash}", 0.9, ["finance"])
        elif f and f.net_profit < 0 and f.cash < 3 * -f.net_profit:
            self.add(agent, "short", "problem", f"Lost {euros(-f.net_profit)} today with only {euros(f.cash)} in the bank", 0.8, ["finance"])

    def visits(self, company: Company, agent: Agent) -> None:
        """What I saw at a rival's, whom I went to see, and who came to see me."""
        for owner_id, decisions in sorted(self.decisions.items()):
            for a in (a for d in decisions if d.day == self.day for a in self.actions[d.id]):
                host = self._company(a.parameters)
                if a.type != "visit_business" or a.status != "executed" or host is None or company.id not in (owner_id, host.id):
                    continue
                other = host if owner_id == company.id else self.ctx.companies[owner_id]
                tags = ["action:visit_business", f"company:{other.id}"]
                if a.parameters.get("purpose") == "network":
                    text = f"I went to see {_quote(other.name)}" if other is host else f"The CEO of {_quote(other.name)} came to see me"
                    self.add(agent, "short", "relationship", f"{text}, only to get to know each other", 0.5, tags)
                elif other is host:  # nobody notices one more customer in the shop
                    tags += [f"market:{m}" for m in self.sells_in[host.id]]
                    saw = _own(a.detail, 400).removeprefix(_own(host.name, 400)).strip()
                    self.add(agent, "short", "competitor", f"I went to look at {_quote(host.name)} myself. It {saw}", 0.65, tags, decision_id=a.decision_id)

    def deals(self, company: Company, agent: Agent) -> None:
        for p in self.proposals:
            if company.id not in (p.from_company_id, p.to_company_id):
                continue
            sent = p.from_company_id == company.id
            other = self.ctx.companies[p.to_company_id if sent else p.from_company_id]
            offer = f"{p.kind} offer" + (f" of {euros(p.amount)}" if p.amount else "")
            name = _quote(other.name)
            verb = {"accepted": "accepted", "rejected": "turned down", "expired": "let lapse"}.get(p.status)
            if verb is None:
                text = f"The {offer} between {name} and me was agreed but could not be completed"
            elif sent:
                text = f"{name} {verb} my {offer}"
            else:
                text = f"I {verb} an {offer} from {name}. They wrote: {_quote(p.message, 80)}"
            event = next((e.id for e in self.events if {e.company_id, e.other_company_id} == {company.id, other.id}), None)
            accepted = p.status == "accepted"
            self.add(agent, "long", "relationship" if accepted else "negotiation", text, 0.75 if accepted else 0.45,
                     [f"company:{other.id}", f"action:propose_{p.kind}"], event_id=event)

    def news(self, company: Company, agent: Agent) -> None:
        mine = self.sells_in[company.id]
        partners = {frozenset((p.from_company_id, p.to_company_id)) for p in self.proposals}
        rivals: list[tuple[bool, int, str, list[str], int | None]] = []
        reported: set[tuple[int, str | None]] = set()
        for e in self.events:
            market = self.ctx.markets[e.market_id].key if e.market_id in self.ctx.markets else None
            tags = [f"market:{market}"] if market else []
            if company.id in (e.company_id, e.other_company_id):
                other_id = e.other_company_id if e.company_id == company.id else e.company_id
                if other_id and frozenset((company.id, other_id)) in partners:
                    continue  # already remembered as a deal
                if not e.major and not other_id:
                    continue  # routine, covered by the decision memory
                kind = e.kind.lower()
                if any(w in kind for w in BAD_WORDS):
                    label = "failure"
                elif other_id:
                    label = "relationship"
                else:
                    label = "success" if any(w in kind for w in GOOD_WORDS) else "strategy"
                if other_id:
                    tags.append(f"company:{other_id}")
                self.add(agent, "long", label, f"On record: {_quote(e.title, 160)}", 0.7 if e.major else 0.5, tags, event_id=e.id)
                continue
            rival = self.ctx.companies.get(e.company_id)  # type: ignore[arg-type]
            if rival is None or not (market in mine if market else e.major and mine & self.sells_in[rival.id]):
                continue
            if "price" in e.kind:
                reported.add((rival.id, market))
            rivals.append((e.major, e.id, f"Rival {_quote(rival.name)}: {_quote(e.title, 140)}", [*tags, f"company:{rival.id}"], e.id))
        for rival_id, decisions in sorted(self.decisions.items()):
            if rival_id == company.id:
                continue
            for a in (a for d in decisions if d.day == self.day for a in self.actions[d.id]):
                # Shelf prices are public, so a rival's executed price change is visible to everyone in the market.
                if a.type != "set_price" or a.status != "executed" or (market := self._market_of(a)) not in mine:
                    continue
                if (rival_id, market) in reported:
                    continue
                product = self.ctx.products[a.parameters["product_id"]]
                rivals.append((False, a.id, f"Rival {_quote(self.ctx.companies[rival_id].name)} now sells {_quote(product.name, 40)} "
                               f"in {market} for {euros(product.price, 2)}", [f"market:{market}", f"company:{rival_id}"], None))
        rivals.sort(key=lambda r: (not r[0], r[4] is None, r[1]))
        for major, _, text, tags, event_id in rivals[:MAX_RIVAL_NEWS]:
            self.add(agent, "short", "competitor", text, 0.6 if major else 0.4, tags, event_id=event_id)

    def judge(self, company: Company, agent: Agent) -> None:
        """Score decisions whose window is complete, then learn from them."""
        history = self.finances[company.id]
        exposure: dict[str, float] = {}
        scores = []
        for d in self.decisions[company.id]:
            if d.outcome_score is not None or d.day + SCORE_WINDOW > self.day:
                continue
            days = range(d.day, d.day + SCORE_WINDOW + 1)
            if any(n not in history for n in days):
                continue
            before = [history[n] for n in range(d.day - SCORE_WINDOW, d.day) if n in history]
            after = [history[n] for n in days]
            was = sum(float(f.net_profit) for f in before) / len(before) if before else 0.0
            now = sum(float(f.net_profit) for f in after[1:]) / SCORE_WINDOW
            equity = before[-1].equity if before else after[0].equity
            d.outcome_score = score_outcome([float(f.net_profit) for f in before], [float(f.net_profit) for f in after], float(equity))
            d.outcome_summary = (
                f"Average daily profit went from {euros(was)} to {euros(now)} in the {SCORE_WINDOW} days after; "
                f"equity moved from {euros(equity)} to {euros(after[-1].equity)}"
            )
            exposure = self._exposure(self.actions[d.id])
            scores.append(d.outcome_score)
            self._highlight(agent, d)
        if not scores:
            return
        self.scores[company.id] = scores
        score = sum(scores) / len(scores)
        signals: dict[str, list[float]] = defaultdict(list)
        for p in self.ctx.products_of(company.id):
            if p.production_target > 0:
                sell_through = max(-1.0, min(1.0, 2 * p.sold_today / p.production_target - 1))
                signals[self.ctx.markets[p.market_id].key].append(0.6 * score + 0.4 * sell_through)
        anchor = initial_tendencies(self.ctx.ceos[company.ceo_id])  # type: ignore[arg-type]
        agent.learned = learn(agent.learned, anchor, exposure, score, {k: sum(v) / len(v) for k, v in signals.items()})

    def _highlight(self, agent: Agent, d: AgentDecision) -> None:
        score = d.outcome_score or 0.0
        done = [a for a in self.actions[d.id] if a.status == "executed" and a.type not in WITHOUT_RESULT]
        kind = "success" if score > 0 else "failure"
        if abs(score) < 0.6 or not done:
            return
        if any(m.kind == kind and m.decision_id and m.day > self.day - HIGHLIGHT_GAP for m in self.memories[agent.id]):
            return
        what = "; ".join(self._describe(a) for a in done[:3])
        self.add(agent, "long", kind, f"On day {d.day} I did: {_own(what, 150)}. {d.outcome_summary}",
                 round(0.5 + 0.3 * abs(score), 3), [t for a in done for t in self._tags(a)], decision_id=d.id)

    def lessons(self) -> None:
        """Every few days: which kinds of action have repeatedly been followed by good or bad results?"""
        uses: dict[int, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
        rows = self.session.execute(
            select(AgentDecision.agent_id, DecisionAction.type, AgentDecision.id, AgentDecision.outcome_score)
            .join(DecisionAction, DecisionAction.decision_id == AgentDecision.id)
            .where(
                AgentDecision.world_id == self.ctx.world.id, AgentDecision.day > self.day - LESSON_WINDOW,
                AgentDecision.outcome_score.is_not(None), DecisionAction.status == "executed",
                DecisionAction.type.not_in(WITHOUT_RESULT),
            )
            .distinct()
            .order_by(AgentDecision.id, DecisionAction.type)
        )
        for agent_id, kind, _, score in rows:
            uses[agent_id][kind].append(score or 0.0)
        for company in self.ctx.live_companies:
            agent = self.ctx.agents[company.id]
            current = {m.tags[0]: m for m in self.memories[agent.id] if m.kind == "lesson"}
            for kind, scores in sorted(uses[agent.id].items()):
                mean = sum(scores) / len(scores)
                agreeing = sum(1 for s in scores if s * mean > 0)
                old = current.pop(f"action:{kind}", None)
                if len(scores) < LESSON_USES or abs(mean) < LESSON_MEAN or agreeing < 0.7 * len(scores):
                    if old:
                        self.forget(agent, [old])
                    continue
                text = (
                    f"When I used {kind.replace('_', ' ')}, {'better' if mean > 0 else 'worse'} results followed in {agreeing} of "
                    f"the last {len(scores)} cases (average score {mean:+.2f} on a scale of -1 to 1)"
                )
                if old:
                    old.content, old.day = text, self.day
                else:
                    self.add(agent, "long", "lesson", text, 0.85, [f"action:{kind}"])
            self.forget(agent, current.values())  # not used for a long time

    def condense(self, company: Company, agent: Agent) -> None:
        if self.day % CONDENSE_EVERY == 0:
            old = [m for m in self.memories[agent.id] if m.scope == "short" and m.day <= self.day - SHORT_DAYS]
            if old:
                self.add(agent, "long", "digest", self._digest(company, old), 0.35, self._top_tags(old))
                self.forget(agent, old)
        archive = next((m for m in self.memories[agent.id] if "archive" in m.tags), None)
        long = [m for m in self.memories[agent.id] if m.scope == "long" and m is not archive]
        if len(long) < LONG_CAP:
            return
        # Least important first, where importance fades slowly with age.
        long.sort(key=lambda m: (m.importance * 0.5 ** ((self.day - m.day) / 200), m.day, m.content))
        dropped = long[: len(long) - LONG_KEEP]
        counts: Counter[str] = Counter(m.kind for m in dropped)
        first = min(m.day for m in dropped)
        if archive:
            for tag in archive.tags:
                name, _, value = tag.partition("=")
                if name == "from":
                    first = min(first, int(value))
                elif value:
                    counts[name] += int(value)
            self.forget(agent, [archive])
        best = max(dropped, key=lambda m: (m.importance, m.day))
        summary = ", ".join(f"{n} {kind}" for kind, n in sorted(counts.items()))
        self.add(agent, "long", "digest", f"Older history since day {first}, no longer remembered in detail: {summary}. Most notable: {best.content[:150]}",
                 0.4, ["archive", f"from={first}", *(f"{k}={n}" for k, n in counts.items())])
        self.forget(agent, dropped)

    def _digest(self, company: Company, old: list[AgentMemory]) -> str:
        first, last = min(m.day for m in old), max(m.day for m in old)
        used = Counter(t[7:].replace("_", " ") for m in old if m.kind == "decision" for t in m.tags if t.startswith("action:"))
        parts = [f"Days {first} to {last}: " + (", ".join(f"{k} on {n} days" for k, n in used.most_common(4)) or "I changed little")]
        if problems := sum(m.kind == "problem" for m in old):
            parts.append(f"{problems} problems")
        rivals = Counter(t for m in old if m.kind == "competitor" for t in m.tags if t.startswith("company:"))
        if rivals:
            top = self.ctx.companies.get(int(rivals.most_common(1)[0][0][8:]))
            if top:
                parts.append(f"most active rival {_quote(top.name)}")
        start, end = self.finances[company.id].get(first), self.finances[company.id].get(last)
        if start and end:
            parts.append(f"equity went from {euros(start.equity)} to {euros(end.equity)}")
        return "; ".join(parts)

    @staticmethod
    def _top_tags(rows: list[AgentMemory]) -> list[str]:
        counts = Counter(t for m in rows for t in m.tags if t.startswith(("market:", "company:")))
        return [t for t, _ in sorted(counts.items(), key=lambda c: (-c[1], c[0]))[:5]]

    def retire(self, company: Company, agent: Agent) -> None:
        """The company is gone: one last memory, and the agent stops."""
        if not any("final" in m.tags for m in self.memories[agent.id]):
            closed = company.closed_day or self.day
            if company.status == "bankrupt":
                text = f"{_own(company.name, 60)} went bankrupt on day {closed}. That was the end of my company"
                for d in self.decisions[company.id]:
                    if d.outcome_score is None:
                        d.outcome_score, d.outcome_summary = -1.0, f"The company went bankrupt on day {closed}"
            else:
                buyer = self.ctx.companies.get(company.acquired_by_company_id or 0)
                by = f" by {_quote(buyer.name)}" if buyer else ""
                text = f"{_own(company.name, 60)} was acquired{by} on day {closed}. My time running it is over"
            event = next((e.id for e in self.events if company.id in (e.company_id, e.other_company_id) and e.major), None)
            self.add(agent, "long", "failure" if company.status == "bankrupt" else "relationship", text, 1.0, ["final"], event_id=event)
        if agent.mind.get("today"):
            agent.mind = {**agent.mind, "today": []}
        if agent.status != "retired":
            agent.status, agent.status_since = "retired", utcnow()

    def run(self) -> None:
        for company in self.ctx.companies.values():
            agent = self.ctx.agents[company.id]
            if company.status not in LIVE:
                self.retire(company, agent)
                continue
            self.today(company, agent)
            self.visits(company, agent)
            self.deals(company, agent)
            self.news(company, agent)
            self.judge(company, agent)
        if self.day % CONDENSE_EVERY == 0:
            self.session.flush()  # the scores just given count too
            self.lessons()
        self.inner_life()
        for company in self.ctx.live_companies:
            self.condense(company, self.ctx.agents[company.id])
        self.session.flush()

    def inner_life(self) -> None:
        """How the day felt. It moves no money, so if it fails the CEOs simply wake up as they were."""
        today = {c: [a for d in ds if d.day == self.day for a in self.actions[d.id]] for c, ds in self.decisions.items()}
        try:
            minds = live_through(self.ctx, Facts(self.finances, today, self.events, self.proposals, self.scores))
        except Exception:
            log.exception("The CEOs' inner life could not be worked out on day %s", self.day)
            return
        for company_id, mind in minds.items():
            agent = self.ctx.agents[company_id]
            before = Mind.model_validate(agent.mind or {})
            agent.mind = mind.model_dump(mode="json")
            self.diary(agent, before, mind)

    def diary(self, agent: Agent, before: Mind, mind: Mind) -> None:
        """Of little weight while it is short-term: the state itself is in every prompt, and must not crowd out what the CEO did."""
        for outing in before.today:
            if felt := next((f for f in mind.feelings if f.company_id == outing.with_company_id and f.day == self.day and f.why.startswith("We ")), None):
                self.add(agent, "short", "relationship", f"{felt.why}, {felt.ceo} and I", 0.25, [f"company:{felt.company_id}", "private"])
        for old in (p for p in mind.past_goals if p.day == self.day):
            text = {"reached": "I reached my goal", "missed": "I missed my goal", "dropped": "I gave up my goal"}[old.result]
            self.add(agent, "long", "success" if old.result == "reached" else "failure", f"{text}: {old.label}", 0.7, ["goal", f"goal:{old.kind}"])
        if mind.goal and mind.goal.started_day == self.day + 1:
            self.add(agent, "short", "strategy", f"I set myself a goal: {mind.goal.label}. {mind.goal.why}", 0.3, ["goal", f"goal:{mind.goal.kind}"])


def record_day(ctx: Context) -> None:
    """Step 16, for the agents. Runs inside the hour 23 transaction, once `company_finances` holds the day."""
    _Recorder(ctx).run()


# --- reading --------------------------------------------------------------------------------------------------


def _interests(report: Mapping[str, Any]) -> dict[str, float]:
    """Tags that matter to this company today, with a weight."""
    company = report.get("company", {})
    markets = {p["market"] for p in report.get("products", [])} | {company.get("focus_market")}
    tags = {f"market:{m}": 0.6 for m in markets if m}
    tags |= {f"region:{r}": 0.3 for r in company.get("regions", [])}
    for rival in report.get("public", {}).get("competitors", []):
        if markets & set(rival.get("markets", [])):
            tags[f"company:{rival['id']}"] = 0.4
    for section, field in (
        ("partnerships", "company_id"), ("investments", "company_id"), ("proposals_sent", "to_company_id"),
        ("proposals_received", "from_company_id"),
    ):
        for row in report.get(section, []):
            tags[f"company:{row[field]}"] = 1.0
    if report.get("finance", {}).get("unpaid_obligations") not in (None, 0, "0", "0.00"):
        tags["finance"] = 1.0
    return tags


def retrieve(
    session: Session, agent_id: int, report: Mapping[str, Any], day: int, short_limit: int = 8, long_limit: int = 10,
    max_characters: int = 4000,
) -> tuple[Memory, ...]:
    """The memories worth reading before today's decision: relevant, important, recent. Oldest first."""
    interests = _interests(report)
    ranked = []
    for m in session.scalars(select(AgentMemory).where(AgentMemory.agent_id == agent_id, AgentMemory.day <= day)):
        relevance = min(1.0, sum(interests.get(t, 0.0) for t in m.tags))
        recency = 0.5 ** ((day - m.day) / (3 if m.scope == "short" else 60))
        ranked.append((-(0.45 * relevance + 0.35 * m.importance + 0.2 * recency), -m.day, m.id, m))
    ranked.sort(key=lambda r: r[:3])
    room = {"short": short_limit, "long": long_limit}
    chosen = []
    for *_, m in ranked:
        if room[m.scope] <= 0 or len(m.content) > max_characters:
            continue
        room[m.scope] -= 1
        max_characters -= len(m.content)
        chosen.append(m)
    chosen.sort(key=lambda m: (m.scope != "long", m.day, m.id))
    return tuple(
        Memory(m.scope, m.kind, m.content, m.day, m.importance, tuple(t for t in m.tags if "=" not in t)) for m in chosen
    )


def recent_decisions(session: Session, agent_id: int, day: int, days: int = 7) -> tuple[PastDecision, ...]:
    """This CEO's decisions of the last `days` days before `day`, oldest first, with what became of each action."""
    decisions = list(
        session.scalars(
            select(AgentDecision)
            .where(AgentDecision.agent_id == agent_id, AgentDecision.day >= day - days, AgentDecision.day < day)
            .order_by(AgentDecision.day)
        )
    )
    actions: dict[int, list[PastAction]] = defaultdict(list)
    if decisions:
        for a in session.scalars(
            select(DecisionAction)
            .where(DecisionAction.decision_id.in_([d.id for d in decisions]))
            .order_by(DecisionAction.decision_id, DecisionAction.position)
        ):
            parameters = {k: v for k, v in a.parameters.items() if k != "type"}
            actions[a.decision_id].append(PastAction(a.type, parameters, a.status, a.detail or ""))
    return tuple(
        PastDecision(
            day=d.day, decision_type=d.decision_type, reasoning_summary=d.reasoning_summary, actions=tuple(actions[d.id]),
            outcome_score=d.outcome_score, outcome_summary=d.outcome_summary,
        )
        for d in decisions
    )
