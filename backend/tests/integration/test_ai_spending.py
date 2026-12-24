"""The spending cap holds in the worst case."""

from decimal import Decimal

import pytest
from integration.test_claude_ceos import KEY, claude, rows, said, sensible  # noqa: F401
from sqlalchemy import func, select

from chaos import ai_check as module
from chaos.ai_check import ai_check
from chaos.db import transaction
from chaos.models import AiCall


@pytest.mark.parametrize("cap", [0.0, 0.5, 1.0, 3.0])
def test_the_cap_holds_when_every_answer_is_as_long_as_allowed(claude, world_id, monkeypatch, capsys, cap):  # noqa: F811
    monkeypatch.setattr(module, "_reachable", lambda settings: None)
    for name in ("AI_NEWS", "CEO_THINK_EVERY_DAYS", "AI_FALLBACK"):  # ai_check sets these itself; this restores them afterwards
        monkeypatch.setenv(f"CHAOS_{name}", {"AI_NEWS": "false", "CEO_THINK_EVERY_DAYS": "1", "AI_FALLBACK": "mock"}[name])
    claude.answer = lambda ask: said(sensible(ask), output_tokens=ask.body["max_tokens"], input_tokens=len(ask.text) // 4)
    assert not ai_check(1, cap, None)
    with transaction() as s:
        assert s.scalar(select(func.coalesce(func.sum(AiCall.cost_usd), 0))) <= Decimal(str(cap))
    assert len([c for c in rows(AiCall) if c.provider == "anthropic"]) == len(claude.asked) and (len(claude.asked) > 0) == (cap >= 0.5)
    assert KEY not in capsys.readouterr().out
