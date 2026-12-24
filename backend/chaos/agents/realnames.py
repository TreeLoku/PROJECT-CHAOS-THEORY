"""Keeps real companies out of text the simulation invents.

Established competitors and suppliers carry the names of real companies. The engine alone decides what is said about
them. A CEO may compete with them, but no sentence written by an agent should make a claim about one, so their names are
taken out of an agent's prose. In the name of a company, product or market they are left for the engine to refuse.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from functools import lru_cache
from typing import Any

BRAND, SUPPLIER = "an established brand", "a supplier"
# Fields of an action that hold a name or a key and no prose.
_NOT_PROSE = {"type", "name", "home_region", "region", "focus_market", "market", "resource", "role", "tier", "kind"}


def _variants(name: str) -> set[str]:
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    forms = {form for n in (name, plain) for form in (n, n.upper(), n.title(), n.capitalize())}
    if re.search(r"\W|\d", name):
        forms |= {name.lower(), plain.lower()}
    return forms  # a single word in lower case may be an ordinary word, such as "shell" or "apple"


@lru_cache(maxsize=256)
def _pattern(names: frozenset[str]) -> re.Pattern[str] | None:
    forms = sorted({re.escape(v) for n in names if len(n.strip()) > 1 for v in _variants(n.strip())}, key=lambda v: (-len(v), v))
    return re.compile(r"(?<!\w)(?:" + "|".join(forms) + r")(?!\w)") if forms else None


def names_one(text: str, names: Iterable[str]) -> bool:
    pattern = _pattern(frozenset(names))
    return bool(pattern and pattern.search(text))


def in_report(report: Mapping[str, Any]) -> tuple[frozenset[str], frozenset[str]]:
    """The brands and the suppliers this report mentions."""
    public = report.get("public") or {}
    brands = {b["name"] for m in public.get("markets", []) for b in m.get("brands", [])}
    return frozenset(brands), frozenset(s["name"] for s in public.get("suppliers", []))


def neutral(decision: Any, report: Mapping[str, Any]) -> Any:
    """The same answer with real companies taken out of its prose."""
    brands, suppliers = in_report(report)
    replacements = [(p, word) for p, word in ((_pattern(brands), BRAND), (_pattern(suppliers), SUPPLIER)) if p]

    def clean(value: Any) -> Any:
        if isinstance(value, str):
            for pattern, word in replacements:
                value = pattern.sub(word, value)
            return value
        if isinstance(value, dict):
            return {k: v if k in _NOT_PROSE else clean(v) for k, v in value.items()}
        return [clean(v) for v in value] if isinstance(value, list) else value

    return clean(decision)
