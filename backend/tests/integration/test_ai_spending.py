"""The spending cap holds in the worst case, and also when the worker dies while Claude is answering."""

import os
import signal
import subprocess
import sys
import time
from decimal import Decimal

import pytest
from integration.test_claude_ceos import KEY, claude, restart, rows, run_until, said, sensible  # noqa: F401
from integration.test_recovery import LOOP, set_world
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


def test_requests_of_a_killed_worker_still_count(claude, world_id, monkeypatch):  # noqa: F811
    """They were sent and may be billed. Otherwise a worker that keeps crashing spends without limit."""

    def slow(ask):
        time.sleep(3)
        return said(sensible(ask))

    run_until(world_id, 1, 5)
    set_world(world_id, status="running")
    claude.answer = slow
    worker = subprocess.Popen([sys.executable, "-c", LOOP, str(world_id)], env=os.environ.copy())
    try:
        deadline = time.monotonic() + 30
        while len(claude.asked) < 6 and time.monotonic() < deadline:
            time.sleep(0.02)
    finally:
        worker.send_signal(signal.SIGKILL)
        worker.wait()
    sent = len(claude.asked)
    assert sent == 6
    calls = rows(AiCall, AiCall.provider == "anthropic")
    assert len(calls) == sent and all(c.usage_estimated and c.cost_usd > 0 for c in calls)
