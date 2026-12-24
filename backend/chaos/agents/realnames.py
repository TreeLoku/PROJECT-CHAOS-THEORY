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


# Names that are also everyday words. In prose they count only with a capital; in the name of a company or product always.
_EVERYDAY = {"apple", "gazelle", "rituals", "shell"}


def _plain(text: str) -> str:
    """The text without accents, character for character, so that positions stay the same."""
    return "".join(unicodedata.normalize("NFKD", c)[:1] or c for c in unicodedata.normalize("NFC", text))


def _form(name: str) -> str:
    """Matches a name in any case, with dots or hyphens between its letters, its words joined or apart, and "&" as "and"."""
    words = [w for w in re.split(r"[\s\-.]+|(&)", _plain(name)) if w]
    parts = [r"(?:&|and)" if w == "&" else r"[.\-]?".join(map(re.escape, w)) for w in words]
    body = r"[\s.\-]*".join(parts)
    return body if name.casefold() in _EVERYDAY else f"(?i:{body})"


@lru_cache(maxsize=256)
def _pattern(names: frozenset[str], strict: bool = False) -> re.Pattern[str] | None:
    forms = []
    for name in sorted((n.strip() for n in names if len(n.strip()) > 1), key=lambda n: (-len(n), n)):
        if name.casefold() in _EVERYDAY and not strict:
            forms += [_form(name), _form(name.upper())]
        else:
            forms.append(f"(?i:{_form(name)})")
    # A plural or a number stuck to the name does not make it another name.
    return re.compile(r"(?<!\w)(?:" + "|".join(forms) + r")(?:[sS]?\d*)(?!\w)") if forms else None


def names_one(text: str, names: Iterable[str], *, strict: bool = False) -> bool:
    """Whether the text names one of these companies. `strict` is for names of companies, products and markets."""
    pattern = _pattern(frozenset(names), strict)
    return bool(pattern and pattern.search(_plain(text)))


def _replace(pattern: re.Pattern[str], word: str, text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    for match in reversed(list(pattern.finditer(_plain(text)))):
        text = text[: match.start()] + word + text[match.end() :]
    return text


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
                value = _replace(pattern, word, value)
            return value
        if isinstance(value, dict):
            return {k: v if k in _NOT_PROSE else clean(v) for k, v in value.items()}
        return [clean(v) for v in value] if isinstance(value, list) else value

    return clean(decision)
