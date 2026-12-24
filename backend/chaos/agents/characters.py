"""Who the CEOs are as people: what they need, how they take a setback, what they do after work.

`styles.py` says how someone runs a business on an ordinary day. This says what moves them away from it. A CEO without an entry
gets `from_traits`.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

Coping = Literal["fight", "withdraw", "reach_out", "dig_in", "gamble"]


@dataclass(frozen=True, slots=True)
class Character:
    coping: Coping  # what stress brings out
    sociable: float  # 0..1, how quickly someone feels alone
    temper: float  # 0..1, how hard a setback hits
    impulse: float  # 0..1, how often something unplanned happens
    needs: Mapping[str, float]  # what happiness is made of; each need counts 1 unless named here
    goals: Mapping[str, float]  # taste for each kind of goal, 0..1; 0.3 unless named here
    loves: tuple[str, ...]  # favourite ways to spend free time, best first
    hobby: str
    impulses: tuple[str, ...]  # what kind of thing gets done on impulse


CHARACTERS: dict[str, Character] = {
    "Aggressive growth strategist": Character(
        "fight", 0.5, 0.6, 0.5, {"status": 1.8, "security": 0.5}, {"grow": 1.0, "expand": 0.9, "known": 0.7, "outdo": 0.6},
        ("run", "party", "drinks", "workout"), "racing model cars", ("stunt", "sale", "visit")),
    "Analytical long-term strategist": Character(
        "dig_in", 0.3, 0.2, 0.1, {"craft": 1.8, "security": 1.3}, {"craft": 0.9, "reserve": 0.6, "grow": 0.5},
        ("papers", "read", "walk", "show"), "a chess problem", ("visit", "bonus")),
    "Innovative entrepreneur": Character(
        "dig_in", 0.4, 0.4, 0.6, {"novelty": 2.0, "craft": 1.5, "status": 0.5}, {"pioneer": 1.0, "craft": 0.9, "ally": 0.4},
        ("hobby", "coffee", "work_late", "show"), "soldering a strange lamp", ("wild_product", "bonus", "visit")),
    "Highly competitive businessman": Character(
        "fight", 0.2, 0.9, 0.3, {"status": 2.4, "company": 0.4}, {"outdo": 1.0, "takeover": 0.8, "grow": 0.6},
        ("workout", "run", "work_late", "drinks"), "the rowing machine", ("sale", "visit", "stunt")),
    "Financially conservative founder": Character(
        "withdraw", 0.4, 0.3, 0.05, {"security": 2.6, "novelty": 0.3}, {"reserve": 1.0, "debt_free": 0.9, "craft": 0.4},
        ("papers", "read", "walk", "dinner"), "a stamp collection", ("bonus",)),
    "Opportunistic entrepreneur": Character(
        "gamble", 0.7, 0.4, 0.7, {"novelty": 1.7}, {"grow": 0.7, "pioneer": 0.6, "expand": 0.6, "known": 0.4},
        ("drinks", "party", "coffee", "show"), "card tricks", ("sale", "offer", "wild_product", "stunt")),
    "Relationship-driven founder": Character(
        "reach_out", 1.0, 0.4, 0.25, {"company": 2.4, "status": 0.6}, {"ally": 1.0, "craft": 0.6, "known": 0.5},
        ("dinner", "coffee", "walk", "show"), "baking for the neighbours", ("offer", "bonus", "visit")),
    "Price-focused competitor": Character(
        "dig_in", 0.3, 0.6, 0.15, {"security": 1.4, "status": 1.2, "novelty": 0.5}, {"grow": 0.8, "reserve": 0.6, "debt_free": 0.6, "outdo": 0.5},
        ("early_start", "work_late", "walk", "papers"), "repairing an old radio", ("sale", "visit")),
    "Visionary investor": Character(
        "withdraw", 0.6, 0.3, 0.2, {"status": 1.5, "novelty": 1.2}, {"takeover": 0.8, "reserve": 0.6, "ally": 0.5, "known": 0.5},
        ("show", "dinner", "papers", "read"), "a new painting for the hall", ("offer", "stunt")),
    "Strategic negotiator": Character(
        "reach_out", 0.6, 0.2, 0.2, {"company": 1.4, "security": 1.2}, {"ally": 0.9, "reserve": 0.5, "takeover": 0.4, "grow": 0.4},
        ("walk", "dinner", "read", "coffee"), "a solitary game of go", ("offer", "visit")),
    "Experimental risk-taker": Character(
        "gamble", 0.8, 0.7, 1.0, {"novelty": 2.6, "security": 0.3}, {"pioneer": 1.0, "known": 0.9, "expand": 0.6},
        ("party", "show", "drinks", "sleep_in"), "painting the living room, again", ("stunt", "wild_product", "sale", "offer", "bonus")),
    "Operational efficiency specialist": Character(
        "dig_in", 0.2, 0.3, 0.08, {"craft": 1.8, "security": 1.4, "novelty": 0.5}, {"craft": 0.8, "debt_free": 0.7, "reserve": 0.7, "grow": 0.4},
        ("run", "early_start", "hobby", "read"), "taking a clock apart and putting it together", ("visit", "bonus")),
}


def character_of(person: Any) -> Character:
    """`person` has the traits of a CEO: a Persona, a Ceo row or a profile."""
    return CHARACTERS.get(person.archetype) or from_traits(person)


def from_traits(p: Any) -> Character:
    risk, new, fight, thrift = (x / 100 for x in (p.risk_tolerance, p.innovation, p.competitiveness, p.financial_discipline))
    coping: Coping = "withdraw" if thrift > 0.7 else "fight" if fight > 0.7 else "gamble" if risk > 0.7 else "dig_in"
    return Character(
        coping, 0.5, fight, risk * new, {"status": 0.5 + fight, "security": 0.5 + 1.5 * thrift, "novelty": 0.5 + new},
        {"outdo": fight, "grow": risk, "reserve": thrift, "debt_free": thrift, "pioneer": new, "craft": new},
        ("walk", "read", "coffee"), "a jigsaw puzzle", ("visit", "sale"))


def chemistry(a: Any, b: Any) -> int:
    """How well two people get on before anything has happened, -30..30: like minds, unless both have to win."""
    distance = abs(a.risk_tolerance - b.risk_tolerance) + abs(a.financial_discipline - b.financial_discipline) + abs(a.innovation - b.innovation)
    warmth = 20 * (character_of(a).sociable + character_of(b).sociable - 0.8)
    clash = 40 * max(0.0, (a.competitiveness + b.competitiveness) / 200 - 0.6)
    return round(max(-30, min(30, 18 - distance / 4 + warmth - clash)))
