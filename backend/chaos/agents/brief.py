"""What a CEO knows when deciding. Every provider, mock or Claude, gets exactly this and nothing else."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

TENDENCIES = (
    "price_aggression", "marketing_intensity", "quality_focus", "expansion_appetite", "debt_appetite", "deal_appetite",
)


def euros(value: Decimal | float, decimals: int = 0) -> str:
    """An amount as people read it: €1,234 or -€1,234.56."""
    text = f"{abs(value):,.{decimals}f}"
    return ("-€" if value < 0 and text.strip("0.,") else "€") + text


@dataclass(frozen=True, slots=True)
class Persona:
    """Who the CEO is. The traits (0..100) are fixed; `learned` moves with measured outcomes (see memory.py).

    `learned` holds the six TENDENCIES (0..1) and "markets": {market key: -1..1}, the CEO's own experience there.
    """

    name: str
    archetype: str
    personality: str
    background: str
    risk_tolerance: int
    innovation: int
    competitiveness: int
    financial_discipline: int
    negotiation_style: str
    ambition: str
    business_strategy: str
    learned: Mapping[str, Any] = field(default_factory=dict)

    def tendency(self, name: str) -> float:
        return min(1.0, max(0.0, float(self.learned.get(name, 0.5))))

    def market_experience(self, key: str) -> float:
        return min(1.0, max(-1.0, float(self.learned.get("markets", {}).get(key, 0.0))))


@dataclass(frozen=True, slots=True)
class Memory:
    scope: str  # short | long
    kind: str
    content: str
    day: int
    importance: float  # 0..1
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PastAction:
    type: str
    parameters: Mapping[str, Any]
    status: str  # pending | executed | rejected | failed
    detail: str = ""


@dataclass(frozen=True, slots=True)
class PastDecision:
    day: int
    decision_type: str
    reasoning_summary: str
    actions: tuple[PastAction, ...] = ()
    outcome_score: float | None = None  # -1..1 once measured
    outcome_summary: str | None = None


@dataclass(frozen=True, slots=True)
class Brief:
    seed: int  # world seed, for the mock strategist's randomness
    day: int
    persona: Persona
    report: Mapping[str, Any]  # company_reports.content, layout in docs/INTERFACES.md
    memories: tuple[Memory, ...] = ()  # already selected for relevance
    decisions: tuple[PastDecision, ...] = ()  # the last days, oldest first
    mind: Mapping[str, Any] = field(default_factory=dict)  # minds.Mind as stored; empty before the first night
