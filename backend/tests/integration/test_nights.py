"""What the CEOs live through at night is recorded exactly once, also when the worker dies in it."""

import os
import signal
import subprocess
import sys

import reckless_ceo
from integration.test_meetings import DIE
from integration.test_recovery import assert_history_is_sound, current_tick, run_ticks, set_world
from sqlalchemy import select

from chaos.agents import service
from chaos.db import transaction
from chaos.models import Agent


def minds(world_id):
    """Of the CEOs who are still in business: the reckless ones go under quickly."""
    with transaction() as s:
        return dict(s.execute(select(Agent.id, Agent.mind).where(Agent.world_id == world_id, Agent.status != "retired", Agent.ceo_id.is_not(None))).all())


def test_a_worker_killed_at_the_close_of_the_day_leaves_one_night(world_id, monkeypatch):
    monkeypatch.setattr(service, "gather_decisions", reckless_ceo.gather_decisions)
    set_world(world_id, status="running")
    run_ticks(world_id, 23)
    for day, point in enumerate(["before the commit", "after the commit", "before the commit", "after the commit"], start=1):
        before = minds(world_id)
        done = subprocess.run([sys.executable, "-c", DIE, str(world_id), point, os.path.dirname(reckless_ceo.__file__)],
                              env=os.environ.copy(), check=False, capture_output=True)
        assert done.returncode == -signal.SIGKILL, done.stderr.decode()[-500:]
        if point == "before the commit":
            assert minds(world_id) == before, "half a night was kept"
            run_ticks(world_id, 1)
        assert current_tick(world_id) == day * 24 - 1
        awake = minds(world_id).values()
        assert len(awake) >= 3
        for mind in awake:
            assert [past["day"] for past in mind["history"]] == list(range(1, day + 1))
        run_ticks(world_id, 23)
    assert_history_is_sound(world_id)
